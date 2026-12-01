#!/bin/sh
# 확인 결과(site/)를 저장소의 data 가지에 보관한다.
#   publish.sh fetch   이전 결과를 site/로 가져온다(처음이면 빈 폴더).
#   publish.sh push    site/의 내용을 data 가지에 올린다.
# data 가지는 매번 커밋 하나로 덮어써서 기록이 쌓이지 않게 한다.
# 저장소 주소는 REMOTE로 준다(GitHub Actions에서는 토큰이 들어간 주소).
set -eu

REMOTE="${REMOTE:?REMOTE(저장소 주소)가 필요합니다}"
BRANCH="${DATA_BRANCH:-data}"
SITE="${SITE:-site}"

case "${1:-}" in
  fetch)
    rm -rf "$SITE"
    mkdir -p "$SITE"
    if git ls-remote --exit-code --heads "$REMOTE" "$BRANCH" >/dev/null 2>&1; then
      tmp="$(mktemp -d)"
      git clone -q --depth=1 --branch "$BRANCH" "$REMOTE" "$tmp"
      rm -rf "$tmp/.git"
      cp -R "$tmp/." "$SITE/"
      rm -rf "$tmp"
      echo "이전 결과를 가져왔습니다."
    else
      echo "이전 결과가 없습니다. 처음 실행으로 봅니다."
    fi
    ;;
  push)
    cd "$SITE"
    rm -rf .git
    git init -q
    git checkout -q -b "$BRANCH"
    git add -A
    git -c user.name="camp-alert" -c user.email="camp-alert@users.noreply.github.com" \
      commit -q -m "확인 결과 $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    git push -q -f "$REMOTE" "$BRANCH"
    rm -rf .git
    echo "결과를 $BRANCH 가지에 올렸습니다."
    ;;
  *)
    echo "사용법: publish.sh fetch|push" >&2
    exit 2
    ;;
esac
