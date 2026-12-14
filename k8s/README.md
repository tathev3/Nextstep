# Kubernetes

## Deploy

Requires Docker Desktop, Minikube, kubectl and OpenSSL.

```sh
bash scripts/deploy-minikube.sh
kubectl --context=nextstep -n nextstep port-forward service/frontend 8081:80
```

Open http://localhost:8081. Use `MINIKUBE_BIN=/absolute/path/to/minikube` if Minikube is outside PATH. The `MINIKUBE_PROFILE` environment variable defaults to `nextstep`.

## Resources

| Resource | Names |
|---|---|
| Namespace | nextstep |
| Deployments | accounts, recruitment, frontend |
| StatefulSets | accounts-db, recruitment-db |
| Services | accounts, recruitment, frontend, accounts-db, recruitment-db |
| ConfigMaps | app-config, frontend-nginx |
| Secret | database-credentials |
| PersistentVolumeClaims | data-accounts-db-0, data-recruitment-db-0 |

Each PostgreSQL instance has its own 1 GiB claim using Minikube's default storage class. The deploy script creates database credentials once and preserves them on subsequent runs. Keep the Secret with existing database volumes. Deleting the cluster can remove persisted data.

Nginx forwards `/api/auth/*` to Accounts and other application routes to Recruitment. Recruitment validates sessions through the Accounts API. Nginx uses the Kubernetes service DNS names. Browser origins are configured for localhost port 8081 in `config.yaml`.

The APIs wait for PostgreSQL using init containers. All workloads define startup, readiness and liveness probes, plus CPU and memory requests and limits. API health probes check the HTTP process. They do not execute database queries. API Deployments use Recreate to serialize startup schema initialization.

This deployment targets a single-node local Minikube cluster. Databases start empty and are independent of Docker Compose volumes.

## Status

```sh
kubectl --context=nextstep -n nextstep get deployments,statefulsets,pods,services,pvc
kubectl --context=nextstep -n nextstep get events --sort-by=.lastTimestamp
curl --fail http://localhost:8081/api/health
curl --fail http://localhost:8081/api/recruitment/health
curl --fail http://localhost:8081/api/jobs
```

## Logs

```sh
kubectl --context=nextstep -n nextstep logs deployment/accounts
kubectl --context=nextstep -n nextstep logs deployment/recruitment
kubectl --context=nextstep -n nextstep logs deployment/frontend
```

## Stop

```sh
minikube -p nextstep stop
```
