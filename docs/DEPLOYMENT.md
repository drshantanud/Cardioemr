# Deploying CardioEMR

This guide takes CardioEMR from the code in this repository to a running service that clinics can use. It is
written for two readers:

- **The clinical owner** (you): read "Decisions you need to make", "What it will look like" and the go-live
  checklist. Those parts need no technical background.
- **Whoever does the setup** (an IT person, a freelancer or an agency): follow steps 1 to 10 in order. They
  assume someone comfortable with a Linux server, a cloud console and `psql`.

CardioEMR holds identifiable health records. Do not put real patient data into it until every item of the
go-live checklist is ticked.

---

## Decisions you need to make

These are open. Each has a recommendation; the rest of the guide is written as if you accept it.

| # | Decision | Recommendation | Why it matters |
|---|---|---|---|
| D1 | **Where to host** | Amazon Web Services (AWS), Mumbai region (`ap-south-1`), with backup copies in Hyderabad (`ap-south-2`) | Keeps all patient data in India. One provider gives you the database, sign-in, the key store and backups in the same region. Azure (Central India, Pune) and Google Cloud (Mumbai, Delhi) also work; the steps change but not the shape. If a government hospital joins, ask whether it needs a MeitY-empanelled cloud. |
| D2 | **Sign-in provider** (who checks passwords and two-factor codes) | **Amazon Cognito, Mumbai region** | Managed service, user data stays in India, built-in two-factor (authenticator app), no server to look after, low cost at clinic scale. **Needs a small code change first** (see "Known gaps"). See the comparison below. |
| D3 | **Session idle timeout** (how long an unattended screen stays signed in) | **15 minutes idle** on shared clinic computers, and a fresh sign-in at least every **12 hours** | Clinic and ward computers are shared. **The app does not lock on idle yet**; this needs a small web change before go-live (see "Known gaps"). |
| D4 | **Who runs it day to day** | An IT person or agency on a small monthly retainer, with you as the owner of the cloud account | Someone must apply updates, watch alerts and test restores. The cloud account itself should be in your (or your organisation's) name, with two-factor on the root login. |
| D5 | **Web address** | A subdomain you own, for example `emr.yourclinic.in` | Needed for HTTPS and for the sign-in provider's redirect address. |
| D6 | **How long to keep backups** | 35 days of point-in-time recovery, plus a monthly snapshot kept for at least 3 years (longer if an ethics committee or sponsor requires it) | Indian medical-record rules and registry protocols set minimum retention; confirm with your institution. Backups never replace the database's own records, which are never deleted. |
| D7 | **Cross-centre patient matching** | Create the key now (step 4), switch matching on later | The database is ready for it, but the API does not yet compute matching keys. Making the key early avoids having to re-key every patient later. |

### Sign-in provider comparison (D2)

| | Amazon Cognito (Mumbai) | Keycloak (self-hosted in India) | Auth0 |
|---|---|---|---|
| Data stays in India | Yes, if the user pool is created in `ap-south-1` | Yes, wherever you run it | Not on standard plans (no India region for public-cloud tenants); only an expensive private-cloud deployment can be placed in Mumbai |
| Who maintains it | AWS | You: another server, database, upgrades and security patches | Auth0 |
| Two-factor | Authenticator app (TOTP); SMS costs extra | Authenticator app, WebAuthn/passkeys | Authenticator app, passkeys, SMS |
| Works with CardioEMR today | **After a small API change**: Cognito access tokens carry no `aud` claim (they carry `client_id`), and the API currently insists on `aud` | Yes, with an "audience" mapper on the client | Yes, with `NEXT_PUBLIC_OIDC_AUDIENCE` set |
| Cost | Low at clinic scale | Server cost plus admin time | Per-user subscription |

**Recommendation: Cognito in Mumbai.** For a small team without a dedicated security engineer, a managed
provider that keeps data in India is the safest choice. Keycloak is the right choice only if you already have
someone who runs Keycloak. Avoid Auth0 unless you are prepared to pay for its private cloud.

---

## What it will look like

```
 Clinic browsers ──HTTPS──> emr.yourclinic.in (one server, Mumbai)
                              │  Caddy: HTTPS certificates, renewed automatically
                              │  Web app (Next.js, port 3000) ──> API (FastAPI, port 8000, local only)
                              │                                       │
 Sign-in: Amazon Cognito <────┘ (browser is sent there to sign in)    │ private network only
 (Mumbai)                                                             v
                                                PostgreSQL 16 (Amazon RDS, Mumbai, two zones)
                                                automatic backups, copies to Hyderabad
 AWS KMS (Mumbai): encryption keys, matching key
```

Three pieces of software run:

1. **The database** (PostgreSQL 16). All rules about who can see what are enforced here, so it must be set
   up exactly as the migrations describe.
2. **The API** (`backend/`, Python). Checks each sign-in token and talks to the database.
3. **The web app** (`web/`, Next.js). What people see. It passes `/api/v1/...` through to the API, so the
   browser only ever talks to one address.

The sign-in provider (D2) is a fourth, managed piece.

---

## Before you start

- **Merge the open pull requests first.** PRs #13 (adverse drug reactions and adherence), #14 (printable
  prescription) and #15 (study team) are ready. Merging them before the first deployment means the database
  starts with migrations 0001 to 0014 and you avoid a second migration round in the first week.
- **Clinical sign-off.** Several catalogue and dictionary items were added for review (the 25 co-prescribed
  drugs from migration 0008, the stent catalogue from 0010, endpoint and adjudication definitions). Migration
  0011 records the clinical sign-off; confirm you are happy with each list before real use.
- **Ethics and law.** Each registry needs ethics committee approval at each centre (the approval reference is
  recorded per centre in step 8). The Digital Personal Data Protection Rules 2025 (notified November 2025)
  phase in over 18 months; get advice on your notices, consent wording, breach reporting and processor
  agreements (AWS, your IT provider).

---

## Step 1: Cloud account

1. Create an AWS account in your organisation's name. Turn on two-factor for the root user, then stop using
   the root user.
2. Create one named login (IAM Identity Center user) for each person who will administer it, each with
   two-factor.
3. In the console, choose **Asia Pacific (Mumbai) `ap-south-1`** at the top right, and create everything
   below in that region.
4. Turn on **CloudTrail** (records every administrative action) and **AWS Budgets** with an alert email, so an
   unexpected bill is noticed in days, not months.

## Step 2: Network

Create a VPC with two public subnets (for the server) and two private subnets (for the database) across two
availability zones. The database must have **no public address**. Security groups:

| Group | Allows in |
|---|---|
| `cemr-web` (server) | 443 and 80 from anywhere (80 only redirects to HTTPS); 22 only from your administrator's IP, or no SSH at all and use AWS Systems Manager Session Manager instead |
| `cemr-db` (database) | 5432 only from `cemr-web` |

## Step 3: Database (Amazon RDS for PostgreSQL)

1. Create an RDS PostgreSQL instance:
   - Engine **PostgreSQL 16** (the migrations and tests target 16).
   - **Multi-AZ** deployment (a standby copy in a second zone takes over if the first fails).
   - Size: `db.t4g.medium` with 50 GB gp3 storage and storage autoscaling is plenty to start.
   - **Encryption at rest on**, using a customer-managed KMS key (create it in step 4 first, or let RDS create
     one).
   - Private subnets only, security group `cemr-db`, "Publicly accessible": **No**.
   - Automated backups: retention **35 days** (D6). Enable "Copy automated backups to another region":
     Hyderabad `ap-south-2`.
   - Deletion protection **on**.
   - Parameter group: set `rds.force_ssl = 1` (refuse unencrypted connections),
     `log_min_duration_statement = 2000` (log slow queries) and leave `log_statement` at `none` or `ddl`, so
     patient data does not end up in logs.
2. Note the **master user** name and password. This login is used **only** to run migrations and for
   administration (steps 5 and 8). The application never uses it.
3. Create the database: connect as the master user and run `CREATE DATABASE cardioemr;`.

> Running your own PostgreSQL on a virtual machine instead of RDS also works, but then backups, failover,
> patching and encryption are yours to arrange. RDS is strongly recommended.

## Step 4: Keys and secrets

Create these in **AWS KMS** and **AWS Secrets Manager** (Mumbai):

| Name | What | How |
|---|---|---|
| `cemr-rds` | Encrypts the database, its backups and snapshots | KMS symmetric key |
| `cemr-ebs` | Encrypts the server's disk (export files live there) | KMS symmetric key |
| `cemr-match-pepper` | The "pepper" for cross-centre patient matching (D7) | KMS key of type **HMAC_256**, key usage "Generate and verify MAC". The secret never leaves KMS: the API asks KMS to compute `HMAC(normalised ABHA / mobile / name+date of birth)` and stores only the result. Allow only the server's role to call `kms:GenerateMac` on it. **Never rotate or delete this key**: every stored matching key depends on it. Turn on a 30-day deletion waiting period and a CloudTrail alarm on any `ScheduleKeyDeletion`. |
| `cemr/db/api-password` | Password of the `cardioemr_api` database login | Secrets Manager, random 40 characters |
| `cemr/export-url-key` | Signs 15-minute download links for research exports (`CEMR_EXPORT_URL_KEY`) | Secrets Manager, random 64 characters. If unset, a random key is made at each start-up and links stop working after a restart. |

Rules for every secret: never in Git, never in a chat or email, never in a screenshot. The server reads them
at start-up through its IAM role.

## Step 5: Run the migrations

Migrations are the SQL files in `db/migrations/`, applied **once each, in number order**, as the RDS master
user. They create the schemas, the security roles (`r_clinician`, `r_nurse`, ...), the `cardioemr_api` login,
row-level security, the audit trail and the reference data and dictionaries.

From the server (step 6) or any machine that can reach the database:

```bash
git clone https://github.com/drshantanud/cardioemr.git && cd cardioemr
git checkout <the release commit on main>
export ADMIN_URL="postgresql://<master user>@<rds endpoint>:5432/cardioemr?sslmode=verify-full&sslrootcert=global-bundle.pem"
# global-bundle.pem: the RDS certificate bundle from https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem

for f in db/migrations/*.sql; do
  echo "applying $f"
  psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -q -f "$f" || { echo "STOPPED at $f"; break; }
done
```

Then give the API login its password (from `cemr/db/api-password`):

```bash
psql "$ADMIN_URL" -c "ALTER ROLE cardioemr_api PASSWORD '<password from Secrets Manager>'"
```

Important:

- **Never load `backend/tests/fixtures.sql`** into this database. It holds test users and test patients.
- There is **no migration tracker yet**: the files are not safe to run twice. Keep a deployment log (date,
  commit, last migration applied, who ran it). For later releases, apply only the new files, in order.
- **Take a manual RDS snapshot before applying any migration** to a database that holds real data.
- Do the first run on a throw-away RDS instance (a "staging" copy), check the app works end to end, then
  repeat on the real one. The test suite was run on stock PostgreSQL 16 as a full superuser; RDS's master user
  is not a full superuser. Everything the migrations need (`pgcrypto`, `citext`, `pg_trgm`, creating roles)
  is allowed on RDS, but confirm it on staging.

Check:

```bash
psql "$ADMIN_URL" -c "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'cardioemr_api'"
# expect: cardioemr_api | f | f
```

## Step 6: Application server

One small virtual machine runs the web app, the API and the HTTPS proxy.

1. Launch an EC2 instance in a public subnet: Ubuntu 24.04 LTS, `t3.medium` (2 vCPU, 4 GB), 30 GB gp3 disk
   encrypted with `cemr-ebs`, security group `cemr-web`, and an IAM role allowed to read the two secrets and
   call `kms:GenerateMac` on `cemr-match-pepper`. Give it an Elastic IP.
2. Install the runtimes: Python 3.12, Node.js 20 or newer, `postgresql-client-16`, and
   [Caddy](https://caddyserver.com/docs/install).
3. Create a service user and folders:

   ```bash
   sudo useradd --system --create-home --home-dir /opt/cardioemr cemr
   sudo -u cemr git clone https://github.com/drshantanud/cardioemr.git /opt/cardioemr/app
   sudo install -d -o cemr -m 700 /var/lib/cardioemr/exports
   ```

4. **API**:

   ```bash
   cd /opt/cardioemr/app/backend
   sudo -u cemr python3.12 -m venv /opt/cardioemr/venv
   sudo -u cemr /opt/cardioemr/venv/bin/pip install -r requirements.txt
   ```

   `/etc/cardioemr/api.env` (owner root, mode 600; fill the secrets in at start-up from Secrets Manager or by
   hand, never commit this file):

   ```
   CEMR_DATABASE_URL=postgresql://cardioemr_api:<password>@<rds endpoint>:5432/cardioemr?sslmode=verify-full&sslrootcert=/etc/cardioemr/global-bundle.pem
   CEMR_OIDC_ISSUER=<issuer URL from step 7>
   CEMR_OIDC_AUDIENCE=cardioemr-api
   CEMR_OIDC_JWKS_URL=<issuer URL>/.well-known/jwks.json
   CEMR_DB_POOL_MAX=10
   CEMR_EXPORT_DIR=/var/lib/cardioemr/exports
   CEMR_EXPORT_URL_KEY=<from cemr/export-url-key>
   CEMR_EXPORT_RETENTION_DAYS=7
   ```

   `/etc/systemd/system/cardioemr-api.service`:

   ```ini
   [Unit]
   Description=CardioEMR API
   After=network-online.target

   [Service]
   User=cemr
   WorkingDirectory=/opt/cardioemr/app/backend
   EnvironmentFile=/etc/cardioemr/api.env
   ExecStart=/opt/cardioemr/venv/bin/uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --workers 2 --proxy-headers
   Restart=always

   [Install]
   WantedBy=multi-user.target
   ```

   The API listens on `127.0.0.1` only; the outside world reaches it only through the web app.

5. **Web app**. The `NEXT_PUBLIC_*` settings are baked in when the app is built, so set them **before**
   `npm run build`, and rebuild whenever they change:

   ```bash
   cd /opt/cardioemr/app/web
   sudo -u cemr npm ci
   sudo -u cemr env \
     NEXT_PUBLIC_OIDC_AUTHORITY=<issuer URL from step 7> \
     NEXT_PUBLIC_OIDC_CLIENT_ID=<app client id from step 7> \
     NEXT_PUBLIC_OIDC_SCOPE="openid profile email" \
     CEMR_API_URL=http://127.0.0.1:8000 \
     npm run build
   ```

   `/etc/systemd/system/cardioemr-web.service`:

   ```ini
   [Unit]
   Description=CardioEMR web app
   After=cardioemr-api.service

   [Service]
   User=cemr
   WorkingDirectory=/opt/cardioemr/app/web
   Environment=NODE_ENV=production CEMR_API_URL=http://127.0.0.1:8000 PORT=3000 HOSTNAME=127.0.0.1
   ExecStart=/usr/bin/npm run start
   Restart=always

   [Install]
   WantedBy=multi-user.target
   ```

   **Never run `web/dev/run-local.sh` or `web/dev/dev-idp.mjs` on this server.** The dev sign-in server lets
   anyone sign in as anyone without a password.

6. Start both: `sudo systemctl daemon-reload && sudo systemctl enable --now cardioemr-api cardioemr-web`.

## Step 7: Sign-in provider (Amazon Cognito, Mumbai)

> Before this step, the API change for Cognito tokens must be merged (see "Known gaps"). With Keycloak or
> Auth0, skip that change and use the notes at the end of this step.

1. In Cognito (region `ap-south-1`) create a **user pool**:
   - Sign-in with **email**. **Turn off self sign-up**: only an administrator creates accounts.
   - **MFA required**, authenticator app (TOTP).
   - Password policy at least 12 characters; account recovery by email.
   - Advanced security / threat protection: on (blocks compromised passwords and brute force), if your plan
     includes it.
2. Add a **domain** for the hosted sign-in page (a Cognito domain, or your own such as `login.yourclinic.in`).
3. Create an **app client**:
   - Type: public client (single-page app), **no client secret**.
   - Flow: authorisation code grant (PKCE), scopes `openid`, `profile`, `email`.
   - Callback URL `https://emr.yourclinic.in/auth/callback`; sign-out URL `https://emr.yourclinic.in/signed-out`.
   - Token lifetimes: access token 15 minutes, ID token 15 minutes, refresh token 12 hours (D3).
4. Values to copy into steps 6 and 8:
   - Issuer: `https://cognito-idp.ap-south-1.amazonaws.com/<user pool id>`
   - JWKS URL: issuer + `/.well-known/jwks.json`
   - App client id: goes into `NEXT_PUBLIC_OIDC_CLIENT_ID` (and, with the Cognito change, the API setting that
     replaces the audience check).

With **Keycloak**: create a realm, a public client with PKCE and the same redirect URLs, require OTP, and add
an "Audience" mapper that puts `cardioemr-api` into access tokens. With **Auth0**: create an API with
identifier `cardioemr-api`, a single-page application, and set `NEXT_PUBLIC_OIDC_AUDIENCE=cardioemr-api`.

## Step 8: Your organisation, centres, staff and registries

There is no administration screen for this yet, so the first set-up is SQL, run as the master user. RLS does
not block the table owner, so these inserts work directly.

For each staff member: first create their account in Cognito, then copy their **`sub`** (the user's unique
id, shown on the user's page in Cognito) into `auth_subject`.

```sql
BEGIN;
INSERT INTO iam.organisations (organisation_name, organisation_type)
VALUES ('Your Heart Clinic', 'clinic') RETURNING organisation_id;           -- note the id

INSERT INTO iam.centres (organisation_id, centre_name, centre_code, address, state_code, contact_phone)
VALUES ('<organisation_id>', 'Pune Main', 'PUN1', '<address>', 'MH', '+91 20 0000 0000')
RETURNING centre_id;                                                         -- centre_code prefixes patient codes

INSERT INTO iam.users (full_name, email, auth_subject, professional_reg_no, home_organisation_id)
VALUES ('Dr Your Name', 'you@yourclinic.in', '<cognito sub>', '<NMC/state council no>', '<organisation_id>')
RETURNING user_id;

INSERT INTO iam.user_centre_roles (user_id, organisation_id, centre_id, role)
VALUES ('<user_id>', '<organisation_id>', '<centre_id>', 'clinician'),
       ('<user_id>', '<organisation_id>', '<centre_id>', 'principal_investigator');
COMMIT;
```

Roles: `assistant`, `nurse`, `clinician`, `research_coordinator`, `principal_investigator`, `centre_admin`.
After PR #14, also set `iam.users.qualifications` (printed on prescriptions).

To open a registry at a centre (after ethics approval):

```sql
UPDATE registry.registry_protocols SET status = 'active', approved_at = now()
 WHERE protocol_code = 'CEMR-HF';                         -- also CEMR-LIPID, CEMR-CAD
INSERT INTO registry.protocol_sites (protocol_id, centre_id, site_pi_user_id, ethics_committee_name,
                                     ethics_approval_ref, ethics_approval_date, site_status, activated_on)
SELECT protocol_id, '<centre_id>', '<PI user_id>', '<EC name>', '<EC ref>', '<date>', 'active', current_date
  FROM registry.registry_protocols WHERE protocol_code = 'CEMR-HF';
```

Appoint each registry's chief investigator (who then manages the study team and export rights from the
**Study team** page, after PR #15):

```sql
INSERT INTO registry.study_memberships (user_id, protocol_id, study_role, can_export, approved_by)
SELECT '<user_id>', protocol_id, 'chief_investigator', true, '<user_id of the approving administrator>'
  FROM registry.registry_protocols WHERE protocol_code = 'CEMR-HF';
```

To remove someone's access: disable the user in Cognito **and** set `iam.users.status = 'deactivated'` (or
revoke the role with `status = 'revoked'`). Never delete user rows: the audit trail refers to them.

## Step 9: HTTPS

1. At your domain registrar, add an `A` record: `emr.yourclinic.in` to the server's Elastic IP.
2. `/etc/caddy/Caddyfile`:

   ```
   emr.yourclinic.in {
       encode gzip
       header Strict-Transport-Security "max-age=31536000; includeSubDomains"
       request_body max_size 20MB
       reverse_proxy 127.0.0.1:3000
   }
   ```

3. `sudo systemctl reload caddy`. Caddy obtains and renews the certificate from Let's Encrypt by itself, and
   redirects plain `http://` to `https://`.

Check: `https://emr.yourclinic.in` shows the sign-in page, the padlock shows a valid certificate, and
`curl -sI http://emr.yourclinic.in` returns a redirect to `https://`. You can also test the address at
<https://www.ssllabs.com/ssltest/> (aim for A).

## Step 10: Backups, monitoring and updates

**Backups**

- RDS automated backups (35 days, point-in-time to any second) and the copy to Hyderabad are set in step 3.
- Add an **AWS Backup** plan for a monthly snapshot of the database kept for the period chosen in D6, with a
  copy to Hyderabad, and turn on its **vault lock** so nobody (including an attacker with your password) can
  delete them early.
- Export files in `/var/lib/cardioemr/exports` are temporary (7 days) and can be recreated; they need no
  backup. A daily EBS snapshot of the server is still useful for quick rebuilds.
- **Test a restore** before go-live and then every three months: restore to a new instance, point a staging
  copy of the app at it, open a patient, and check the audit trail is intact with
  `SELECT count(*) FILTER (WHERE NOT ok) FROM audit.verify_chain('<centre_id>')` (expect 0; the chain key is
  the centre id, or `global` for shared tables). Write down how long it took. A backup that has never been
  restored is not a backup.

**Monitoring** (CloudWatch alarms that email you and your IT person):

- Database CPU above 80% for 15 minutes, free storage below 20%, connections near the limit.
- Server status check failed; disk above 80%.
- An uptime check every 5 minutes on `https://emr.yourclinic.in/api/v1/openapi.json` (answers without
  signing in).
- KMS key scheduled for deletion; root account sign-in.

**Updates**

- Turn on Ubuntu unattended security upgrades on the server, and RDS minor-version auto-upgrade in a
  maintenance window (for example Sunday 02:00 IST).
- To release a new version of CardioEMR: snapshot the database, `git pull` the release commit, apply only
  the new migrations in order (step 5), `pip install -r requirements.txt`, rebuild the web app (step 6.5),
  `sudo systemctl restart cardioemr-api cardioemr-web`, and sign in to check. Do it outside clinic hours.

---

## Known gaps to close before real patients

These are code or set-up items, not decisions. Each is small; ask for them as pull requests once D2 and D3 are
decided.

| Gap | Effect | Fix |
|---|---|---|
| API requires `aud` in access tokens | Cognito tokens are refused (Keycloak and Auth0 are fine) | Let the API accept Cognito's `client_id` claim in place of `aud` when configured for Cognito |
| Cognito sign-out | Cognito's discovery document has no standard sign-out endpoint, so "Sign out" clears the app but may leave the Cognito session open | Call Cognito's `/logout` endpoint on sign-out |
| No idle timeout in the web app | An unattended screen stays signed in while the tab is open (tokens are kept only for the tab; closing it does sign out) | Lock after the chosen idle time (D3) and require a fresh sign-in |
| No migration tracker | Someone must remember which migrations were applied | A small script that records applied files in a table and applies only new ones |
| No administration screen | Centres, staff and roles are added by SQL (step 8) | A centre-admin page, when the number of staff makes SQL tedious |
| CI runs only the API and database tests | Web app type checks, unit tests and build are not checked on each pull request | Add the web checks to `.github/workflows/ci.yml` |
| Cross-centre matching not built in the API | No effect until a patient is seen at a second centre | Compute matching keys through KMS `GenerateMac` (key from step 4) |

---

## Go-live checklist

**Decisions**
- [ ] D1 to D7 decided and written down.
- [ ] Open pull requests (#13, #14, #15) merged; the "Known gaps" fixes for your sign-in provider and idle
      timeout merged.
- [ ] Clinical sign-off of drug, stent and endpoint catalogues confirmed.
- [ ] Ethics approval for each registry at each centre; consent forms and privacy notice reviewed under the
      DPDP Rules.

**Security**
- [ ] Root account has two-factor and is not used day to day; each administrator has a named login.
- [ ] Database not publicly reachable; SSL enforced; encryption at rest on; deletion protection on.
- [ ] `cardioemr_api` is not a superuser and has no BYPASSRLS (step 5 check).
- [ ] Test fixtures were not loaded; the dev sign-in server is not running anywhere.
- [ ] Secrets only in Secrets Manager or root-only files on the server; none in Git or chat.
- [ ] Matching key created in KMS with deletion alarm; only the server role can use it.
- [ ] Sign-in provider: self sign-up off, two-factor required, token lifetimes set.
- [ ] HTTPS works with a valid certificate; HTTP redirects to HTTPS.

**Resilience**
- [ ] Automated backups 35 days, copied to Hyderabad; monthly snapshots with vault lock.
- [ ] One full restore tested and timed.
- [ ] Alarms reach two people; uptime check is green.

**Users and data**
- [ ] Organisation, centres, staff and roles created; each person signed in once and set up two-factor.
- [ ] Each role tried on staging with dummy patients: register, consult and sign, prescribe and print,
      enrol in a registry, report an event, request and approve an export.
- [ ] A named person knows how to remove a leaving staff member's access the same day.
- [ ] Deployment log started (date, commit, last migration, who).
