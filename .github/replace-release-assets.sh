#!/usr/bin/env bash
set -euo pipefail

tag=$1
shift
assets=("$@")
repo="repos/$GITHUB_REPOSITORY"
run="${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
tag_lookup="$repo/git/ref/tags/$tag"
tag_ref="$repo/git/refs/tags/$tag"

release=$(gh api "$repo/releases/tags/$tag")
release_id=$(jq -er 'select(.draft == false and .immutable != true) | .id' <<< "$release")
original_tag=$(gh api "$tag_lookup" --jq .object.sha)
asset_api="$repo/releases/assets"
release_assets="$repo/releases/$release_id/assets"

declare -A old_ids new_ids
staged=()
for asset in "${assets[@]}"; do
  old_ids[$asset]=$(jq -er --arg name "$asset" '.assets[] | select(.name == $name) | .id' <<< "$release")
  staged_name="replacement-$run-$asset"
  cp -- "$asset" "$staged_name"
  staged+=("$staged_name")
done

gh release upload "$tag" "${staged[@]}" --repo "$GITHUB_REPOSITORY"
uploaded=$(gh api "$release_assets")
for asset in "${assets[@]}"; do
  expected="sha256:$(sha256sum "$asset" | cut -d ' ' -f 1)"
  new_ids[$asset]=$(jq -er --arg name "replacement-$run-$asset" --arg digest "$expected" \
    '.[] | select(.name == $name and .state == "uploaded" and .digest == $digest) | .id' <<< "$uploaded")
done

rename_asset() {
  gh api --method PATCH "$asset_api/$1" -f "name=$2" >/dev/null
}

renamed_old=()
promoted_new=()
tag_update_attempted=false
rollback() {
  local status=$?
  if [[ $status -eq 0 ]]; then
    return
  fi
  set +e
  if [[ $tag_update_attempted == true ]]; then
    current=$(gh api "$tag_lookup" --jq .object.sha)
    if [[ "$current" == "$GITHUB_SHA" && "$original_tag" != "$GITHUB_SHA" ]]; then
      gh api --method PATCH "$tag_ref" -f "sha=$original_tag" -F force=true >/dev/null ||
        echo "::error::Could not restore tag $tag"
    fi
  fi
  for asset in "${promoted_new[@]}"; do
    rename_asset "${new_ids[$asset]}" "replacement-$run-$asset" ||
      echo "::error::Could not move the replacement $asset out of the way"
  done
  for asset in "${renamed_old[@]}"; do
    rename_asset "${old_ids[$asset]}" "$asset" ||
      echo "::error::Could not restore the original $asset"
  done
}
trap rollback EXIT

for asset in "${assets[@]}"; do
  renamed_old+=("$asset")
  rename_asset "${old_ids[$asset]}" "previous-$run-$asset"
done
for asset in "${assets[@]}"; do
  promoted_new+=("$asset")
  rename_asset "${new_ids[$asset]}" "$asset"
done

[[ "$(gh api "$tag_lookup" --jq .object.sha)" == "$original_tag" ]]
tag_update_attempted=true
gh api --method PATCH "$tag_ref" -f "sha=$GITHUB_SHA" -F force=true >/dev/null
[[ "$(gh api "$tag_lookup" --jq .object.sha)" == "$GITHUB_SHA" ]]
trap - EXIT

for asset in "${assets[@]}"; do
  gh api --method DELETE "$asset_api/${old_ids[$asset]}" >/dev/null ||
    echo "::warning::Could not remove the superseded $asset"
done
