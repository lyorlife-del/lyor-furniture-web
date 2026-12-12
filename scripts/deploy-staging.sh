#!/usr/bin/env bash
set -euo pipefail

main_sha() { gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/main" --jq '.object.sha'; }
run_service() { gcloud run services "$@" --project="$PROJECT" --region="$REGION" --quiet; }
run_job() { gcloud run jobs "$@" --project="$PROJECT" --region="$REGION" --quiet; }
request() { curl --fail --silent --show-error --retry 4 --retry-all-errors --max-time 20 "$@"; }

tip="$(main_sha)"
if [[ "$tip" != "$GITHUB_SHA" ]]; then
  echo "::notice::A newer main commit is available. Skipping this deployment."
  exit 0
fi

publish_image() {
  local image="$REGISTRY/$PROJECT/$REPOSITORY/$1" digest
  docker push "$image:$GITHUB_SHA" >&2 || return 1
  digest="$(gcloud artifacts docker images describe "$image:$GITHUB_SHA" \
    --project="$PROJECT" --format='value(image_summary.digest)')" || return 1
  [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]] || return 1
  printf '%s@%s\n' "$image" "$digest"
}

active_traffic() {
  run_service describe "$1" --format=json | jq -er '
    [.status.traffic[] | select((.percent // 0) > 0)]
    | select(length > 0 and (map(.percent) | add) == 100 and all(.[]; .revisionName))
    | map("\(.revisionName)=\(.percent)") | join(",")'
}

candidate() {
  run_service describe "$1" --format=json |
    jq -ce --arg tag "$tag" '.status.traffic[] | select(.tag == $tag)'
}

gcloud auth configure-docker "$REGISTRY" --quiet
api_image="$(publish_image fastapi)"
web_image="$(publish_image web)"
old_api_traffic="$(active_traffic "$API_SERVICE")"
old_web_traffic="$(active_traffic "$WEB_SERVICE")"
old_job_image="$(run_job describe "$ODOO_JOB" --format='value(spec.template.spec.template.spec.containers[0].image)')"
[[ -n "$old_job_image" ]]

tag="ci-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
api_tagged=false
web_tagged=false
api_changed=false
web_changed=false
job_changed=false
committed=false

cleanup() {
  local result=$?
  if [[ "$committed" == false ]]; then
    if [[ "$job_changed" == true ]]; then
      run_job update "$ODOO_JOB" --image="$old_job_image" >/dev/null || { echo '::error::Could not restore the reconciliation job image.'; result=1; }
    fi
    if [[ "$web_changed" == true ]]; then
      run_service update-traffic "$WEB_SERVICE" --to-revisions="$old_web_traffic" >/dev/null || { echo '::error::Could not restore storefront traffic.'; result=1; }
    fi
    if [[ "$api_changed" == true ]]; then
      run_service update-traffic "$API_SERVICE" --to-revisions="$old_api_traffic" >/dev/null || { echo '::error::Could not restore API traffic.'; result=1; }
    fi
  fi
  if [[ "$web_tagged" == true ]]; then
    run_service update-traffic "$WEB_SERVICE" --remove-tags="$tag" >/dev/null || echo '::warning::Could not remove the storefront test tag.'
  fi
  if [[ "$api_tagged" == true ]]; then
    run_service update-traffic "$API_SERVICE" --remove-tags="$tag" >/dev/null || echo '::warning::Could not remove the API test tag.'
  fi
  exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

run_service update "$API_SERVICE" --image="$api_image" --no-traffic --tag="$tag"
api_tagged=true
api_candidate="$(candidate "$API_SERVICE")"
api_url="$(jq -er '.url' <<< "$api_candidate")"
api_revision="$(jq -er '.revisionName' <<< "$api_candidate")"
request --header "Authorization: Bearer $API_ID_TOKEN" "$api_url/api/v1/health" | jq -e '.status == "ok"' > /dev/null

run_service update "$WEB_SERVICE" --image="$web_image" --no-traffic --tag="$tag"
web_tagged=true
web_candidate="$(candidate "$WEB_SERVICE")"
web_url="$(jq -er '.url' <<< "$web_candidate")"
web_revision="$(jq -er '.revisionName' <<< "$web_candidate")"

tip="$(main_sha)"
if [[ "$tip" != "$GITHUB_SHA" ]]; then
  echo '::notice::Main advanced while preparing the revisions. Skipping this deployment.'
  exit 0
fi

api_changed=true
run_service update-traffic "$API_SERVICE" --to-revisions="$api_revision=100"

check_storefront() {
  local origin="$1" catalogue media content_type
  request "$origin/api/health/ready" | jq -e '.status == "ready"' > /dev/null
  catalogue="$(request "$origin/api/catalog?mode=rent&city=noida")"
  jq -e '
    (.total | type == "number") and (.items | type == "array")
    and all(.items[]; if (.id | startswith("odoo-live-")) then
      (.variantsEnabled | type == "boolean") and (.catalogueActive | type == "boolean")
    else true end)' <<< "$catalogue" > /dev/null
  media="$(jq -r '[.items[].image | strings | select(test("^/api/odoo-images/odoo-live-[0-9]+/[0-9a-f]{64}$"))][0] // empty' <<< "$catalogue")"
  if [[ -n "$media" ]]; then
    content_type="$(request "$origin$media" -o /dev/null -w '%{content_type}')"
    [[ "$content_type" =~ ^image/(jpeg|png|webp)$ ]]
  fi
  request "$origin/" -o "$RUNNER_TEMP/lyor-staging-home.html"
  grep -qi 'LYOR' "$RUNNER_TEMP/lyor-staging-home.html"
}

check_storefront "$web_url"
tip="$(main_sha)"
if [[ "$tip" != "$GITHUB_SHA" ]]; then
  echo '::notice::Main advanced during verification. Restoring the previous API traffic.'
  exit 0
fi

job_changed=true
run_job update "$ODOO_JOB" --image="$api_image"
tip="$(main_sha)"
if [[ "$tip" != "$GITHUB_SHA" ]]; then
  echo '::notice::Main advanced while updating the reconciliation job. Restoring the previous release.'
  exit 0
fi
web_changed=true
run_service update-traffic "$WEB_SERVICE" --to-revisions="$web_revision=100"
check_storefront 'https://lyor-staging-web-15040804081.asia-east1.run.app'
committed=true

printf 'Deployed %s and %s from commit %s to Taiwan staging. Updated the %s job image.\n' \
  "$web_revision" "$api_revision" "$GITHUB_SHA" "$ODOO_JOB" >> "$GITHUB_STEP_SUMMARY"
