# Nextstep

Job posting and application management platform for employers and job seekers.

## Stack

- React and Vite frontend served by Nginx
- FastAPI Accounts service for registration, login and sessions
- FastAPI Recruitment service for jobs, applications, PDF CVs and interviews
- Kafka messaging from Recruitment to the Notifications service
- Persistent SQLite notification inbox
- Separate PostgreSQL databases for Accounts and Recruitment
- Docker Compose and Kubernetes deployment on Minikube

## Docker Compose

Create `.env` from `.env.example` and set `POSTGRES_PASSWORD`. Keep the password when reusing existing database volumes.

```sh
docker compose up --build -d --wait
```

Open http://localhost:8080.

```sh
docker compose down
```

## Kubernetes

Install Docker Desktop, Minikube and kubectl, then start Docker Desktop.

```sh
bash scripts/deploy-minikube.sh
kubectl --context=nextstep -n nextstep port-forward service/frontend 8081:80
```

Open http://localhost:8081. The port-forward process must remain running.

The deployment script builds the four application images with Docker and loads them into Minikube and creates database credentials on the first run. Repeated runs retain credentials and persistent database volumes. Keep the Secret when reusing database volumes. Minikube uses separate databases from Docker Compose.

```sh
kubectl --context=nextstep -n nextstep get pods,services,pvc
minikube -p nextstep stop
```

See [Kubernetes configuration](k8s/README.md).

## Messaging

Submitting a PDF application creates an `application.submitted` event. Recruitment is the producer. It stores the event in its PostgreSQL outbox in the same transaction as the application, then publishes it to Kafka topic `nextstep.applications.v1`.

Notifications is the consumer. It stores an employer notification in its own SQLite volume, then commits the Kafka offset. The employer dashboard displays the inbox through authenticated `GET /api/notifications`. Replayed event IDs produce one notification. Invalid messages are retained in the consumer's `rejected_events` table.

The publisher retries pending events when Kafka recovers. Kafka and notification data use persistent volumes. The local Kafka deployment has one broker and replication factor 1.

```sh
docker compose logs -f recruitment notifications
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --describe --topic nextstep.applications.v1
docker compose exec notifications python -m unittest app.test_consumer -v
```

## Frontend development

Requires Node.js 24 or later and the Docker Compose backend.

```sh
cd frontend
npm ci
npm run dev -- --port 5173 --strictPort
```

## Tests

With Docker Compose running, execute the integration tests.

```sh
docker compose exec -e TEST_API_BASE=http://frontend/api accounts python -m unittest app.test_auth -v
docker compose run --rm --no-deps migrate python -m unittest app.test_jobs -v
```

The tests create and clean up their own accounts, jobs and applications.
