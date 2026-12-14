#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
MINIKUBE_BIN="${MINIKUBE_BIN:-minikube}"
PROFILE="${MINIKUBE_PROFILE:-nextstep}"
kube() { kubectl --context="$PROFILE" "$@"; }

command -v "$MINIKUBE_BIN" >/dev/null
command -v kubectl >/dev/null
command -v docker >/dev/null
command -v openssl >/dev/null
"$MINIKUBE_BIN" start -p "$PROFILE" --driver=docker --cpus=2 --memory=3072
for component in accounts recruitment notifications frontend; do
    if [[ "$component" == frontend ]]; then
        build_path=frontend
    else
        build_path="services/$component"
    fi
    image_version=0.3.0
    if [[ "$component" == accounts ]]; then image_version=0.2.0; fi
    docker build -t "nextstep-$component:$image_version" "$build_path"
    "$MINIKUBE_BIN" -p "$PROFILE" image load "nextstep-$component:$image_version" --overwrite=true
done
docker pull postgres:17-alpine
"$MINIKUBE_BIN" -p "$PROFILE" image load postgres:17-alpine

docker pull apache/kafka:4.1.2
"$MINIKUBE_BIN" -p "$PROFILE" image load apache/kafka:4.1.2

kube apply -f k8s/namespace.yaml
if ! kube -n nextstep get secret database-credentials >/dev/null 2>&1; then
    credentials_file=$(mktemp)
    trap 'rm -f "$credentials_file"' EXIT
    chmod 600 "$credentials_file"
    printf 'accounts-password=%s\nrecruitment-password=%s\n' \
        "$(openssl rand -hex 24)" "$(openssl rand -hex 24)" > "$credentials_file"
    kube -n nextstep create secret generic database-credentials --from-env-file="$credentials_file"
    rm -f "$credentials_file"
    trap - EXIT
fi
kube apply -k k8s
for database in accounts-db recruitment-db kafka; do
    kube -n nextstep rollout status "statefulset/$database" --timeout=300s
done
kube -n nextstep wait --for=condition=complete job/kafka-init --timeout=300s
for component in accounts recruitment notifications frontend; do
    kube -n nextstep rollout restart "deployment/$component"
    kube -n nextstep rollout status "deployment/$component" --timeout=300s
done
kube -n nextstep get pods,services,pvc
printf '\nOpen the app after running this in another terminal:\n'
printf 'kubectl --context=%s -n nextstep port-forward service/frontend 8081:80\n' "$PROFILE"
printf 'http://localhost:8081\n'
