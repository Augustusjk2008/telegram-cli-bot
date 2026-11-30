#!/usr/bin/env bash
# Linux x86-64 offline portable package: build, verify and (optionally) publish.
# Independent from publish-release.sh: it never edits VERSION, commits or creates tags.
# Run it for a version whose release commit and tag already exist.
set -Eeuo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/.." && pwd)"
artifacts_dir="$script_dir/artifacts"
stage_root="$script_dir/stage"
portable_builder="$script_dir/portable-linux/build_portable.py"
portable_smoke="$script_dir/portable-linux/smoke.py"
runtime_cache="$script_dir/cache/linux-x64"
front_dir="$repo_root/front"
version_file="$repo_root/VERSION"
package_base_name="orbit-safe-claw"
release_legal_verifier="$repo_root/scripts/verify_release_legal_files.py"
required_release_legal_files=(
  "LICENSE"
  "NOTICE"
  "THIRD_PARTY_NOTICES.md"
  "TRADEMARKS.md"
  "CONTRIBUTING.md"
  "front/dist/THIRD_PARTY_LICENSES.txt"
)
required_theme_files=(
  "bot/web/theme_presets.json"
  "bot/web/theme_illustrations.json"
)

python_bin="${PYTHON:-python3}"
if [[ -z "${PYTHON:-}" && -x "$repo_root/.venv/bin/python" ]]; then
  python_bin="$repo_root/.venv/bin/python"
fi
npm_bin="${NPM:-npm}"

version=""
repository="Augustusjk2008/telegram-cli-bot"
release_notes_file=""
mode="BuildAndPublish"
allow_dirty_worktree=0
portable_archive=""
checksum_file=""
release_dist=""
cleanup_dirs=()

write_step() {
  printf '[步骤] %s\n' "$1"
}

write_info() {
  printf '[信息] %s\n' "$1"
}

fail() {
  printf '[错误] %s\n' "$1" >&2
  exit 1
}

cleanup() {
  local path
  for path in "${cleanup_dirs[@]}"; do
    rm -rf -- "$path"
  done
}
trap cleanup EXIT

usage() {
  cat <<'USAGE'
用法:
  .release-local/publish-portable.sh --version <version> [options]

Linux x86-64 离线绿色版（.tgz）的独立打包脚本，与 publish-release.sh 互不依赖。
不会修改 VERSION、提交代码或创建 tag；发布前需要 tag v<version> 已指向当前 HEAD 并已推送。

选项:
  --version, -Version <version>                 版本号，如 1.0.3 或 v1.0.3，必须与 VERSION 一致
  --repository, -Repository <repo>              GitHub 仓库，默认 Augustusjk2008/telegram-cli-bot
  --release-notes-file, -ReleaseNotesFile <md>  Release 尚不存在时使用的 body 文件
  --mode, -Mode <mode>                          BuildAndPublish | BuildOnly | PublishOnly
  --allow-dirty-worktree, -AllowDirtyWorktree   BuildOnly 时允许 tracked dirty
  --help, -h                                    显示帮助
USAGE
}

require_value() {
  local option="$1"
  local value="${2:-}"
  if [[ -z "$value" || "$value" == -* ]]; then
    fail "$option 缺少参数值。"
  fi
}

parse_args() {
  while (($# > 0)); do
    case "$1" in
      --version=*)
        version="${1#*=}"
        ;;
      --repository=*)
        repository="${1#*=}"
        ;;
      --release-notes-file=*)
        release_notes_file="${1#*=}"
        ;;
      --mode=*)
        mode="${1#*=}"
        ;;
      --version|-Version)
        require_value "$1" "${2:-}"
        version="$2"
        shift
        ;;
      --repository|-Repository)
        require_value "$1" "${2:-}"
        repository="$2"
        shift
        ;;
      --release-notes-file|-ReleaseNotesFile)
        require_value "$1" "${2:-}"
        release_notes_file="$2"
        shift
        ;;
      --mode|-Mode)
        require_value "$1" "${2:-}"
        mode="$2"
        shift
        ;;
      --allow-dirty-worktree|-AllowDirtyWorktree)
        allow_dirty_worktree=1
        ;;
      --help|-h)
        usage
        exit 0
        ;;
      *)
        fail "未知参数: $1"
        ;;
    esac
    shift
  done
}

run_checked_command() {
  local working_directory="$1"
  local failure_message="$2"
  shift 2

  set +e
  (cd "$working_directory" && "$@")
  local exit_code=$?
  set -e

  if [[ $exit_code -ne 0 ]]; then
    fail "$failure_message (退出码 $exit_code)"
  fi
}

git_output() {
  local failure_message="$1"
  shift
  local output
  set +e
  output="$(cd "$repo_root" && git "$@" 2>&1)"
  local exit_code=$?
  set -e
  if [[ $exit_code -ne 0 ]]; then
    if [[ -n "$output" ]]; then
      fail "$failure_message: $output"
    fi
    fail "$failure_message"
  fi
  printf '%s\n' "$output"
}

normalize_version() {
  local value="$1"
  value="${value#"${value%%[![:space:]]*}"}"
  value="${value%"${value##*[![:space:]]}"}"
  if [[ "$value" == v* ]]; then
    value="${value#v}"
  fi
  printf '%s' "$value"
}

assert_valid_version() {
  local value="$1"
  if [[ ! "$value" =~ ^[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]+)?$ ]]; then
    fail "版本号格式无效: $value。请使用如 1.0.3 或 1.0.3-beta.1。"
  fi
}

normalize_github_repository() {
  local value="$1"
  value="${value#"${value%%[![:space:]]*}"}"
  value="${value%"${value##*[![:space:]]}"}"
  value="${value%/}"
  case "$value" in
    https://github.com/*)
      value="${value#https://github.com/}"
      ;;
    ssh://git@github.com/*)
      value="${value#ssh://git@github.com/}"
      ;;
    git@github.com:*)
      value="${value#git@github.com:}"
      ;;
  esac
  value="${value%.git}"
  if [[ ! "$value" =~ ^[0-9A-Za-z_.-]+/[0-9A-Za-z_.-]+$ ]]; then
    fail "GitHub 仓库格式无效: $1"
  fi
  printf '%s' "$value"
}

assert_origin_matches_repository() {
  local expected_repository="$1"
  local fetch_url
  local push_url
  local fetch_repository
  local push_repository

  fetch_url="$(git_output "读取 origin fetch URL 失败" remote get-url origin | head -n 1)"
  push_url="$(git_output "读取 origin push URL 失败" remote get-url --push origin | head -n 1)"
  fetch_repository="$(normalize_github_repository "$fetch_url")"
  push_repository="$(normalize_github_repository "$push_url")"

  if [[ "${fetch_repository,,}" != "${expected_repository,,}" ]]; then
    fail "origin fetch URL 指向 $fetch_repository，但发布仓库为 $expected_repository。"
  fi
  if [[ "${push_repository,,}" != "${expected_repository,,}" ]]; then
    fail "origin push URL 指向 $push_repository，但发布仓库为 $expected_repository。"
  fi
}

get_app_version() {
  if [[ ! -f "$version_file" ]]; then
    fail "未找到版本文件: $version_file"
  fi
  local value
  value="$(tr -d '\r\n' < "$version_file")"
  if [[ -z "${value//[[:space:]]/}" ]]; then
    fail "版本文件为空: $version_file"
  fi
  printf '%s' "$value"
}

resolve_release_notes_file() {
  local path_text="$1"
  if [[ -z "${path_text//[[:space:]]/}" ]]; then
    printf '\n'
    return
  fi

  local candidate="$path_text"
  if [[ "$candidate" != /* ]]; then
    candidate="$repo_root/$candidate"
  fi
  if [[ ! -f "$candidate" ]]; then
    fail "未找到 Release Notes 文件: $candidate"
  fi
  realpath "$candidate"
}

get_worktree_status() {
  local tracked_only="${1:-0}"
  local args=(status --short)
  if [[ "$tracked_only" == "1" ]]; then
    args+=(--untracked-files=no)
  fi

  local output
  set +e
  output="$(cd "$repo_root" && git "${args[@]}")"
  local exit_code=$?
  set -e
  if [[ $exit_code -ne 0 ]]; then
    fail "无法读取 git 状态。"
  fi
  printf '%s\n' "$output" | sed '/^[[:space:]]*$/d'
}

# Publishing attaches the archive to an existing tag, so the tag must name the exact commit
# that is checked out and clean: the archive manifest records that commit.
assert_publishable_tag() {
  local release_tag="$1"
  local head_commit
  head_commit="$(git_output "读取 HEAD 失败" rev-parse HEAD | head -n 1)"

  local tag_commit
  set +e
  tag_commit="$(cd "$repo_root" && git rev-list -n 1 "refs/tags/$release_tag" 2>/dev/null)"
  local tag_exit=$?
  set -e
  if [[ $tag_exit -ne 0 || -z "$tag_commit" ]]; then
    fail "未找到 tag $release_tag。请先用 publish-release.sh 创建并推送发布提交与 tag。"
  fi
  if [[ "$tag_commit" != "$head_commit" ]]; then
    fail "tag $release_tag 不指向当前 HEAD，请检出该 tag 的提交后再发布绿色版。"
  fi

  local remote_tag
  set +e
  remote_tag="$(cd "$repo_root" && git ls-remote --tags origin "refs/tags/$release_tag" 2>/dev/null)"
  local remote_exit=$?
  set -e
  if [[ $remote_exit -ne 0 ]]; then
    fail "无法读取 origin 上的 tag $release_tag。"
  fi
  if [[ -z "$remote_tag" ]]; then
    fail "origin 上不存在 tag $release_tag，请先推送 tag。"
  fi
  write_info "tag 已校验: $release_tag"
}

invoke_portable_front_build() {
  write_step "构建绿色版前端（根路径资源）"
  (cd "$front_dir" && TCB_FRONT_BUILD_ROOT_BASE=1 TCB_FRONT_DIST_DIR="$release_dist" "$npm_bin" run build) \
    || fail "前端构建失败"
  run_checked_command "$front_dir" "前端构建资源路径校验失败" env TCB_FRONT_DIST_DIR="$release_dist" node scripts/verify-build-assets.mjs
}

assert_files_in_stage() {
  local stage_dir="$1"
  local description="$2"
  shift 2
  local missing=()
  local relative_path
  for relative_path in "$@"; do
    if [[ ! -f "$stage_dir/$relative_path" ]]; then
      missing+=("$relative_path")
    fi
  done
  if ((${#missing[@]} > 0)); then
    fail "绿色版暂存区缺少$description: ${missing[*]}"
  fi
}

copy_tracked_files_to_stage() {
  local stage_dir="$1"
  write_step "复制 tracked 文件到暂存区"

  while IFS= read -r -d '' relative_path; do
    if [[ -z "$relative_path" ]]; then
      continue
    fi
    local source_path="$repo_root/$relative_path"
    local destination_path="$stage_dir/$relative_path"
    mkdir -p "$(dirname "$destination_path")"
    cp -p "$source_path" "$destination_path"
  done < <(cd "$repo_root" && git ls-files -z -- ':(exclude).web_announcements.json' ':(exclude).web_announcement_reads.json')

  if [[ ! -d "$release_dist" ]]; then
    fail "未找到绿色版前端构建产物: $release_dist"
  fi
  local front_dist_target="$stage_dir/front/dist"
  rm -rf "$front_dist_target"
  mkdir -p "$(dirname "$front_dist_target")"
  cp -a "$release_dist" "$front_dist_target"

  assert_files_in_stage "$stage_dir" "预置主题文件" "${required_theme_files[@]}"
  assert_files_in_stage "$stage_dir" "必需法律文件（请确认文件已由 Git 跟踪）" "${required_release_legal_files[@]}"
}

new_tar_gz_archive() {
  local source_dir="$1"
  local destination_file="$2"
  local tar_options=()
  if [[ "$(uname -s)" == Linux ]]; then tar_options+=(--hard-dereference); fi
  run_checked_command "$repo_root" "创建 tgz 包失败" tar "${tar_options[@]}" -C "$source_dir" -czf "$destination_file.tmp" .
  mv -f "$destination_file.tmp" "$destination_file"
}

write_distribution_marker() {
  local root="$1"
  local package_kind="$2"
  local platform="$3"
  local marker_version="$4"
  cat > "$root/.distribution.json" <<JSON
{
  "packageKind": "$package_kind",
  "platform": "$platform",
  "version": "$marker_version",
  "updateProtocol": 1
}
JSON
  run_checked_command "$repo_root" "生成更新清单失败" \
    "$python_bin" "$repo_root/scripts/update_package.py" create --root "$root" --source-root "$repo_root"
}

build_portable_archive() {
  local normalized_version="$1"
  mkdir -p "$artifacts_dir" "$stage_root" "$runtime_cache"

  release_dist="$(mktemp -d "$stage_root/frontend.XXXXXX")"
  cleanup_dirs+=("$release_dist")
  invoke_portable_front_build

  local source_identity
  source_identity="$("$python_bin" "$repo_root/scripts/update_package.py" identity --source-root "$repo_root" --plain)" || fail "无法固定绿色版源码身份"
  read -r TCB_RELEASE_SOURCE_COMMIT TCB_RELEASE_SOURCE_FINGERPRINT <<< "$source_identity"
  export TCB_RELEASE_SOURCE_COMMIT TCB_RELEASE_SOURCE_FINGERPRINT

  local stage_dir
  stage_dir="$(mktemp -d "$stage_root/linux-x64-portable-${normalized_version}.XXXXXX")"
  cleanup_dirs+=("$stage_dir")
  copy_tracked_files_to_stage "$stage_dir"

  write_step "构建 Linux x64 离线绿色版"
  run_checked_command "$repo_root" "打包 Linux 离线运行时失败" "$python_bin" -B "$portable_builder" "$stage_dir" "$runtime_cache"
  write_distribution_marker "$stage_dir" "linux-portable" "linux-x64" "$normalized_version"
  new_tar_gz_archive "$stage_dir" "$portable_archive"
}

assert_archive_contains_legal_files() {
  if [[ ! -f "$release_legal_verifier" ]]; then
    fail "未找到发布归档法律文件校验器: $release_legal_verifier"
  fi
  run_checked_command "$repo_root" "绿色版法律文件校验失败" \
    "$python_bin" "$release_legal_verifier" "$portable_archive"
}

assert_archive_update_payload() {
  local normalized_version="$1"
  local require_clean="$2"
  local commit
  commit="$(git_output "读取待发布提交失败" rev-parse HEAD | head -n 1)"
  local arguments=(verify --version "$normalized_version" --commit "$commit" --source-root "$repo_root")
  [[ "$require_clean" == "1" ]] && arguments+=(--require-clean)
  arguments+=("$portable_archive")
  run_checked_command "$repo_root" "绿色版版本、提交或文件完整性校验失败" \
    "$python_bin" "$repo_root/scripts/update_package.py" "${arguments[@]}"
}

new_sha256_file() {
  local path="$1"
  local hash
  if command -v sha256sum >/dev/null 2>&1; then
    hash="$(sha256sum "$path" | awk '{print tolower($1)}')"
  elif command -v shasum >/dev/null 2>&1; then
    hash="$(shasum -a 256 "$path" | awk '{print tolower($1)}')"
  else
    fail "未找到 sha256sum 或 shasum，无法生成校验文件。"
  fi
  if [[ -z "$hash" ]]; then
    fail "生成校验值失败: $path"
  fi

  local checksum_path="${path}.sha256"
  printf '%s  %s\n' "$hash" "$(basename "$path")" > "$checksum_path"
  printf '%s\n' "$checksum_path"
}

get_github_token_from_credential_helper() {
  local output
  set +e
  output="$(printf 'protocol=https\nhost=github.com\n\n' | GIT_TERMINAL_PROMPT=0 GCM_INTERACTIVE=Never git -c credential.interactive=false credential fill 2>/dev/null)"
  local exit_code=$?
  set -e
  if [[ $exit_code -ne 0 ]]; then
    printf '\n'
    return
  fi

  local line
  while IFS= read -r line; do
    if [[ "$line" == password=* ]]; then
      printf '%s' "${line#password=}"
      return
    fi
  done <<< "$output"
  printf '\n'
}

publish_portable_asset() {
  local release_tag="$1"
  local repo="$2"
  local release_notes_path="$3"

  if [[ -z "$(command -v gh || true)" ]]; then
    fail "未找到 gh 命令，请先安装 GitHub CLI。"
  fi

  if [[ -z "${GH_TOKEN:-}" ]]; then
    local helper_token
    helper_token="$(get_github_token_from_credential_helper)"
    if [[ -n "$helper_token" ]]; then
      export GH_TOKEN="$helper_token"
      write_info "已从 git credential helper 载入 GitHub 凭据。"
    fi
  fi

  write_step "上传绿色版到 Release $release_tag"
  local arguments=(--repo "$repo" --tag "$release_tag")
  if [[ -n "$release_notes_path" ]]; then arguments+=(--notes-file "$release_notes_path"); fi
  run_checked_command "$repo_root" "发布 GitHub Release 资源失败" \
    "$python_bin" "$script_dir/publish_assets.py" "${arguments[@]}" "$portable_archive" "$checksum_file"
}

main() {
  parse_args "$@"
  if [[ -z "${version//[[:space:]]/}" ]]; then
    usage
    fail "缺少必填参数 --version。"
  fi
  case "$mode" in
    BuildAndPublish|BuildOnly|PublishOnly)
      ;;
    *)
      fail "Mode 无效: $mode。可选值: BuildAndPublish, BuildOnly, PublishOnly。"
      ;;
  esac
  [[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]] || fail "Linux 绿色版需要在 x86-64 Linux 构建机上打包，Windows 请使用 publish-portable.ps1。"

  local normalized_version
  normalized_version="$(normalize_version "$version")"
  assert_valid_version "$normalized_version"
  local normalized_repository
  normalized_repository="$(normalize_github_repository "$repository")"
  local release_tag="v$normalized_version"
  local should_build=1
  local should_publish=1
  if [[ "$mode" == "PublishOnly" ]]; then
    should_build=0
  fi
  if [[ "$mode" == "BuildOnly" ]]; then
    should_publish=0
  fi

  write_step "检查工作区状态"
  if [[ "$should_publish" == "1" ]]; then
    # The archive records the commit and a dirty flag; a published archive must come from a clean release commit.
    assert_origin_matches_repository "$normalized_repository"
    if [[ -n "$(get_worktree_status 0)" ]]; then
      fail "工作区存在未提交改动，不能发布绿色版；请先用 publish-release.sh 提交并打 tag，或使用 BuildOnly 本地构建。"
    fi
  elif [[ "$allow_dirty_worktree" == "1" ]]; then
    write_info "已允许使用当前未提交改动生成本地产物。"
  elif [[ -n "$(get_worktree_status 1)" ]]; then
    fail "存在未提交的 tracked 改动，请先提交后再生成本地产物，或显式使用 --allow-dirty-worktree。"
  fi

  local current_version
  current_version="$(get_app_version)"
  if [[ "$current_version" != "$normalized_version" ]]; then
    fail "绿色版要求 VERSION 当前即为 $normalized_version，当前值为 $current_version；本脚本不会修改版本号。"
  fi
  if [[ "$should_publish" == "1" ]]; then
    assert_publishable_tag "$release_tag"
  fi

  local release_notes_path=""
  if [[ "$should_publish" == "1" ]]; then
    release_notes_path="$(resolve_release_notes_file "$release_notes_file")"
  fi

  portable_archive="$artifacts_dir/${package_base_name}-linux-x64-portable-${normalized_version}.tgz"
  write_info "当前模式: $mode"
  if [[ "$should_build" == "1" ]]; then
    build_portable_archive "$normalized_version"
  else
    write_info "PublishOnly 模式，复用现有产物。"
    [[ -f "$portable_archive" ]] || fail "未找到 Linux 绿色版包: $portable_archive"
    local source_identity
    source_identity="$("$python_bin" "$repo_root/scripts/update_package.py" identity --source-root "$repo_root" --plain)" || fail "无法固定绿色版源码身份"
    read -r TCB_RELEASE_SOURCE_COMMIT TCB_RELEASE_SOURCE_FINGERPRINT <<< "$source_identity"
    export TCB_RELEASE_SOURCE_COMMIT TCB_RELEASE_SOURCE_FINGERPRINT
  fi

  assert_archive_contains_legal_files
  assert_archive_update_payload "$normalized_version" "$should_publish"
  run_checked_command "$repo_root" "Linux 离线包启动校验失败" "$python_bin" -B "$portable_smoke" "$portable_archive"
  write_info "绿色版包: $portable_archive"
  checksum_file="$(new_sha256_file "$portable_archive")"

  if [[ "$should_publish" == "1" ]]; then
    run_checked_command "$repo_root" "发布前源码身份发生变化" \
      "$python_bin" "$repo_root/scripts/update_package.py" identity --source-root "$repo_root" --verify
    publish_portable_asset "$release_tag" "$normalized_repository" "$release_notes_path"
  else
    write_info "已跳过 GitHub Release 发布。"
  fi

  printf '[完成] 绿色版流程结束\n'
}

main "$@"
