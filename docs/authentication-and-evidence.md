# Authentication and private evidence

Backend milestone B2. No accounts are created at startup. All accounts must be registered by actual users; no default passwords or admin keys exist.

## First real account

Start the backend and open `/docs`. Use `POST /api/auth/register` with a chosen username (3–64 ASCII letters, digits, dot, underscore or hyphen) and a password (12–128 characters). Usernames are case-insensitive. Passwords are exact and are never trimmed. Registration always creates a citizen account, including the first account.

Use `POST /api/auth/login` with the same credentials. Copy the returned token into Swagger's **Authorize** bearer-token field. Keep this token private; it expires after eight hours. `POST /api/auth/logout` revokes that token immediately. Tokens are not JWTs: they are 256-bit opaque random values, with only their SHA-256 digests stored in the database. Passwords use scrypt with independent random salts (`N=16384, r=8, p=5`).

## Granting staff or administrator access

An operator with local filesystem/database access may grant a role to an already registered real account from the backend directory:

```sh
python -m app.manage set-role YOUR_REGISTERED_USERNAME staff --reason "Approved maintenance operator"
```

Use `admin` instead of `staff` for an authorized administrator. Use `citizen` to remove staff privileges. This command records the prior/new role and reason, revokes existing sessions, and never creates an account. The user must log in again. There is no public role-changing endpoint. Protect access to the database and operator shell.

## Permissions

| Operation | Citizen | Staff | Admin |
| --- | --- | --- | --- |
| Submit citizen report | Yes | Yes | Yes |
| Submit inspection | No | Yes | Yes |
| List/detail records, add/download evidence | Own records | All | All |
| Lifecycle, assessment, map data, dashboard, intelligence | No | Yes | Yes |
| Withdraw evidence | No | No | Yes |

Existing records without an owner remain staff-only. Existing lifecycle events without an actor remain unknown; no history is fabricated. A missing or inaccessible incident/evidence returns 404 to avoid disclosing another citizen's data.

## Evidence

Uploads are limited to 10 MiB and stored under generated UUID filenames outside any public static route. JPEG, PNG and WebP images must pass Pillow verification and full decoding; images are limited to 20 megapixels and one frame. PCM WAV is checked for valid framing, 1–2 channels, supported sample width, 8–192 kHz and a maximum duration of five minutes. MP3, MP4, Ogg and WebM are rejected until a decoder is implemented. No transcription or visual AI interpretation is claimed.

An identical content digest within the same incident returns the existing evidence record, including retries under different filenames. Withdrawn content cannot be silently re-added. A database uniqueness index resolves concurrent duplicate uploads. Downloads require authorization, use attachment disposition and send `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`. Original uploaded bytes are preserved; metadata such as image EXIF is not stripped. Old uploads without validation digests are withheld from download until revalidated.

Administrator deletion revokes access in the database before removing bytes. If the filesystem fails, the API returns 503 and bytes remain private; retry deletion or run retention cleanup. Evidence metadata and audit records are retained. Crash-created orphan bytes and backup erasure are not automatically reconciled in B2.

## Retention

Choose a retention period appropriate for the deployment; no policy is invented or enabled automatically. Preview from the backend directory:

```sh
python -m app.manage retention --days 90
```

Add `--apply` only to execute the selected policy. It withdraws dated evidence older than the cutoff and retries byte purging for previously withdrawn evidence. Individual deletion failures do not stop the batch; `failed_ids` lists evidence requiring another purge attempt. Legacy evidence with unknown creation dates is not selected by age. Retention is an explicit local operator command, not a scheduled task.

## Abuse limits and deployment boundaries

Registration is limited to 10 attempts per source IP per minute. Login is limited to 30 attempts per source IP and 10 per username per minute. Counters are stored in the database and shared across workers. Fixed windows permit a burst around a boundary; edge controls are still needed. Requests are bounded before parsing (64 KiB for JSON routes, 11 MiB including multipart overhead for evidence). Response data is not cacheable.

This milestone does not supply TLS termination, email verification, account recovery, MFA, distributed edge throttling, malware scanning or encrypted remote storage. Decoding a file is not an antivirus check. Configure trusted proxy handling carefully; do not trust arbitrary forwarded client addresses. Avoid publishing the API until deployment hardening and PostgreSQL verification are complete.

## Technical references

- [OWASP password storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
- [OWASP session management guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
- [Pillow image verification and decoding](https://pillow.readthedocs.io/en/stable/reference/Image.html)
