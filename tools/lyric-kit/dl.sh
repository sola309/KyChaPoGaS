"$(dirname "$0")/.venv-sep/bin/hf" download facebook/stem-fission --include 'stem-fission-v1-Large-*' --local-dir models/stem-fission
"$(dirname "$0")/.venv-sep/bin/hf" download becruily/bs-roformer-karaoke --local-dir models/karaoke
"$(dirname "$0")/.venv-sep/bin/hf" download Qwen/Qwen3-ForcedAligner-0.6B --local-dir models/qwen3-fa
"$(dirname "$0")/.venv-sep/bin/hf" download Lonian/Phonsa --include 'Japanese*' --local-dir models/phonsa
"$(dirname "$0")/.venv-sep/bin/hf" download NextFire/mms-300m-ForcedAligner-karaoke-ja-Latn --local-dir models/mms-karaoke-ja
echo DONE
