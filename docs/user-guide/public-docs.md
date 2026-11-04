# Public documents

**Audience:** operators, API consumers
**Last verified:** 2026-11-04

Generated documents can be read without authentication, but only through an organization's verified custom domain.

## 1. Resolution rule

```http
GET /docs/{doc_slug}
Host: docs.customer.example
```

The server:

1. Reads the `Host` header.
2. Strips any port and lowercases the hostname.
3. Finds an organization whose `custom_domain` matches exactly.
4. Requires `custom_domain_verified_at` to be non-null.
5. Looks up the document by `org_id` and `slug`.

If any step fails, the response is `404`:

```json
{"detail": "docs domain not recognized"}
```

or

```json
{"detail": "doc not found"}
```

There is no public route that uses the organization id, and no public route on the API hostname. `https://api.example.com/docs/pet-store-api` does not resolve unless `api.example.com` itself is a verified organization domain.

## 2. Configuring a domain

There is no API. A database administrator sets:

```sql
UPDATE organizations
SET custom_domain = 'docs.customer.example',
    custom_domain_verified_at = now()
WHERE id = 42;
```

Then:

1. Point DNS at the server.
2. Add the domain to Nginx or let the default server block receive it.
3. Issue a certificate for the domain.
4. Preserve the original `Host` header in the proxy.

The application does not perform DNS ownership verification. `custom_domain_verified_at` is a manual assertion.

`custom_domain` has no unique constraint. If two organizations claim the same domain, resolution is ambiguous and returns whichever row the query finds. Audit for duplicates before enabling a domain.

## 3. Response

The public response uses the internal document shape:

```json
{
  "id": 5,
  "org_id": 7,
  "source_id": 3,
  "title": "Pet Store API",
  "slug": "pet-store-api",
  "current_content_md": "# Pet Store API\n...",
  "version": 4,
  "updated_at": "2026-11-04T10:05:00Z",
  "git_export_enabled": false
}
```

Notes:

- The body is JSON, not HTML. A customer-facing site must render the markdown itself.
- `org_id`, `source_id`, and `git_export_enabled` are exposed. They are not secrets, but they are more than the minimum needed.
- There is no ETag or conditional GET. Clients can compare `version` or `updated_at`.
- There is no cache-control policy specific to public docs. Put caching in Nginx or a CDN if needed, and account for publish latency.
- There is no search, index, or listing endpoint. You must know the slug.

## 4. Authentication and CSRF

The public route is a `GET`, so:

- No cookies are required.
- No CSRF token is required.
- A logged-in user gets the same public response; the route does not use the session.

The route is rate-limited to 100 requests per minute per client IP. As with all routes, the effective client IP depends on correct proxy-header handling.

## 5. TLS and hostnames

- Each custom domain needs a certificate that covers it. Use certbot with multiple `-d` names or a wildcard certificate.
- Do not redirect the custom domain to the API hostname before proxying; that changes `Host`.
- Do not use a proxy that normalizes `Host` to its upstream name.
- HTTP to HTTPS redirects are fine as long as the final request carries the custom `Host`.

Example Nginx server block:

```nginx
server {
    listen 443 ssl http2;
    server_name docs.customer.example;

    ssl_certificate     /etc/letsencrypt/live/docs.customer.example/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/docs.customer.example/privkey.pem;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

## 6. Caching

If you cache public documents:

- Key the cache by `Host` and path; the same slug can exist on different domains.
- Invalidate on document publish. There is no webhook, so use a short TTL or poll `version`.
- Do not cache `404` responses for long; a newly created document or newly verified domain should become visible quickly.
- Respect the client IP rate limit; a shared CDN cache reduces origin load but also hides client identity from the API.

## 7. Security considerations

- Public documents are readable by anyone who knows the domain and slug.
- Slugs are derived from source names and are guessable. Do not publish confidential content.
- The domain is the only tenant selector. A misconfigured proxy that rewrites `Host` can serve the wrong tenant's document or return `404`.
- An unverified domain never resolves, even if `custom_domain` is set.
- There is no per-document public/private flag. If a source has a document, it is public on the verified domain.

## 8. Troubleshooting

| Symptom | Check |
|---|---|
| `docs domain not recognized` | `Host` header, exact `custom_domain`, and `custom_domain_verified_at` |
| `doc not found` | Slug and organization id; the slug is per org |
| Works on server, fails through proxy | Proxy is rewriting `Host` |
| Certificate error | Certificate does not cover the custom domain |
| Wrong tenant's document | Duplicate `custom_domain` rows or a shared wildcard mapping |
| Rate limited | 100/minute per client IP; check forwarded-header handling |
| Stale content | CDN/cache TTL; compare `version` with the authenticated API |

See [Known limitations](../known-limitations.md) and [Troubleshooting](../operations/troubleshooting.md).
