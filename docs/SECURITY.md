# Security and privacy

## What is stored, and for how long

| Data | Protection | Kept |
|---|---|---|
| Profile answers, chat messages, notes, application numbers, document fields, file names | Encrypted columns (Fernet: AES-128-CBC with HMAC-SHA256) | Until the person deletes them or the account |
| Uploaded files | Encrypted before they reach the disk | 180 days (`SCHEMESETU_DOCUMENT_RETENTION_DAYS`) or until deleted |
| Passwords | argon2id | With the account |
| Sessions | Only a hash of the token | 14 days (`SCHEMESETU_SESSION_DAYS`) |
| Guest data | As above | 7 days without use (`SCHEMESETU_GUEST_DAYS`) |
| Aadhaar | A page recognised as an Aadhaar card is refused and its file removed. Aadhaar and PAN numbers in other documents are masked | Never |
| Usage statistics | Event names and counts, no names or answers | In the database |

People can download everything held about them and delete their account from the Account page. Deleting removes the files,
conversations, applications and profile.

## Access

- Roles: citizen (guest or registered), reviewer, administrator. Admin routes are closed unless a role or
  `SCHEMESETU_ADMIN_TOKEN` allows them. With no token set, there is no token access.
- Session cookies are HttpOnly and SameSite=Lax, and Secure over HTTPS. Requests that change something also need an
  `X-SchemeSetu` header, which another site cannot send.
- Every lookup of personal data is scoped to its owner. Someone else's id answers 404.
- Sign-in, registration, guest creation, questions, uploads and recommendations are rate limited.
- Security events (sign-ins, failed sign-ins, registrations, account deletions, admin actions) are listed in the admin console.

## Language model safety

- Retrieved text is untrusted. Sentences that try to give instructions are dropped, and the rest reaches the model inside a
  randomly named fence, marked as data.
- Every sentence of a generated answer is checked. One that cites a clause that was not provided, or contains a figure that
  is not in the evidence, is removed.
- The model has no tools, cannot change data and cannot set a verdict.
- The check does not catch a wrong statement that uses real clauses and real figures. The benchmark recorded one such case
  (see "Known limits" in the [README](../README.md)).

## Uploads and fetching

- Type is detected from the content, not the name. Size and page limits apply, and images are guarded against
  decompression bombs.
- The admin tool that fetches web pages accepts only HTTPS addresses on government domains, checks the resolved address, and
  refuses private networks.

## Operating it safely

1. Set `SCHEMESETU_SECRET_KEY` and keep a copy outside the server. Without it the encrypted data cannot be read.
2. Serve over HTTPS. Behind a proxy set `FORWARDED_ALLOW_IPS` to the proxy's address and `SCHEMESETU_TRUST_PROXY=true`.
3. Back up the database and the storage folder together.

## What this is not

There has been no external security audit or penetration test. Rate limits are kept in memory per process, so several
workers each count separately. There is no e-mail delivery, so there is no password reset and no address verification.

Please report a vulnerability privately through GitHub (Security, Report a vulnerability), not in a public issue.
