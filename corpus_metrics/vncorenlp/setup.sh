#!/usr/bin/env bash
# Rebuild the pinned VnCoreNLP toolchain used for ViGoMix CMI/SPF.
#   1. Java: Temurin 21.0.13+9 installed per user with mise (no sudo).
#   2. VnCoreNLP: official repository at a fixed commit; jar and models checked against SHA256SUMS.
#   3. Wrapper: corpus_metrics/vncorenlp/ViGoMixAnnotate.java compiled against the jar.
# From the checkout root: bash corpus_metrics/vncorenlp/setup.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
JAVA_PIN="temurin-21.0.13+9.0.LTS"
REPO="https://github.com/vncorenlp/VnCoreNLP.git"
COMMIT="62bbc58fe5d113c898eae112656be97dcf50b3a0"
DEST="$ROOT/tools/VnCoreNLP"
BUILD="$ROOT/tools/vncorenlp_build"

if ! JAVA_DIR="$(mise where "java@$JAVA_PIN" 2>/dev/null)" || [[ ! -x "$JAVA_DIR/bin/javac" ]]; then
  mise install "java@$JAVA_PIN"
  JAVA_DIR="$(mise where "java@$JAVA_PIN")"
fi
JAVA_BIN="$JAVA_DIR/bin"
"$JAVA_BIN/java" -version 2>&1 | head -1

if [ ! -d "$DEST/.git" ]; then
  git init -q "$DEST"
  git -C "$DEST" remote add origin "$REPO"
fi
if ! git -C "$DEST" cat-file -e "$COMMIT^{commit}" 2>/dev/null; then
  git -C "$DEST" fetch -q --depth 1 origin "$COMMIT"
fi
git -C "$DEST" checkout -q "$COMMIT"
test "$(git -C "$DEST" rev-parse HEAD)" = "$COMMIT"

(cd "$DEST" && sha256sum --check --strict "$ROOT/corpus_metrics/vncorenlp/SHA256SUMS")

mkdir -p "$BUILD"
"$JAVA_BIN/javac" --release 21 -encoding UTF-8 -cp "$DEST/VnCoreNLP-1.2.jar" -d "$BUILD" \
  "$ROOT/corpus_metrics/vncorenlp/ViGoMixAnnotate.java"
echo "VnCoreNLP toolchain ready: $DEST (commit $COMMIT), wrapper in $BUILD"
