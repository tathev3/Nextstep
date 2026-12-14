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
| Deployments | accounts, recruitment, notifications, frontend |
| StatefulSets | accounts-db, recruitment-db, kafka |
| Services | accounts, recruitment, notifications, frontend, accounts-db, recruitment-db, kafka |
| ConfigMaps | app-config, frontend-nginx |
| Secret | database-credentials |
| PersistentVolumeClaims | data-accounts-db-0, data-recruitment-db-0, data-kafka-0, notifications-data |
| Job | kafka-init |

Each PostgreSQL instance has its own 1 GiB claim using Minikube's default storage class. The deploy script creates database credentials once and preserves them on subsequent runs. Keep the Secret with existing database volumes. Deleting the cluster can remove persisted data.

Nginx forwards `/api/auth/*` to Accounts, `/api/notifications` to Notifications, and other application routes to Recruitment. Recruitment validates sessions through the Accounts API. Nginx uses the Kubernetes service DNS names. Browser origins are configured for localhost port 8081 in `config.yaml`.

The APIs wait for PostgreSQL using init containers. All workloads define startup, readiness and liveness probes, plus CPU and memory requests and limits. API health probes check the HTTP process. They do not execute database queries. API Deployments use Recreate to serialize startup schema initialization.

This deployment targets a single-node local Minikube cluster. Databases start empty and are independent of Docker Compose volumes.

Recruitment publishes application events to `nextstep.applications.v1` through its persistent outbox. Notifications consumes them with manual offset commits and deduplicates by event ID. Kafka runs in single-node KRaft mode with a 1 GiB claim. Notifications uses a separate 1 GiB SQLite claim and one replica with Recreate updates. The `kafka-init` Job creates the topic idempotently.

```sh
kubectl --context=nextstep -n nextstep logs deployment/recruitment
kubectl --context=nextstep -n nextstep logs deployment/notifications
kubectl --context=nextstep -n nextstep exec kafka-0 -- /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --describe --topic nextstep.applications.v1
```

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
