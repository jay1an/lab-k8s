# Candidate Secret references (values never in Git)

All Policy Secrets must exist in the `lab-policy` namespace; Kubernetes cannot
reference a Secret across namespaces. If a value is produced in another
namespace, project it explicitly (operator-run, after approval):

```sh
kubectl -n <source-ns> get secret <name> -o json \
  | jq 'del(.metadata.namespace,.metadata.resourceVersion,.metadata.uid,.metadata.creationTimestamp)' \
  | kubectl -n lab-policy apply -f -
```

| Secret | Keys | Used by |
| --- | --- | --- |
| `lab-policy-db` | `url` | Policy `LAB_POLICY_DATABASE_URL` |
| `lab-policy-csrf` | `key` | Policy CSRF key |
| `lab-policy-coder-read` | `token` | RO Coder token (`workspace:read,template:read,user:read`) |
| `lab-policy-tokens` | `runtime`, `storage`, `provisioner` | internal role tokens |
| `lab-resources-read` | `token` | Resources read token |
| `lab-coder-oidc` | `client_secret` | Coder OIDC client (W3 Coder Deployment) |
| `lab-idp-db` | `username`, `password` | Keycloak DB |
| `lab-idp-admin` | `username`, `password` | Keycloak bootstrap admin |
| `lab-idp-users` | `member_password`, `admin_password` | five-character synthetic users (operator) |
| `lab-idp-tls` | `tls.crt`, `tls.key` | IdP HTTPS (joint TLS window) |

No Secret value, token, password or private key is committed or printed.
