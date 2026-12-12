# yak

OpenAI API を使った翻訳 CLI。

## インストール

```
make setup    # 開発環境
make install  # uv tool としてインストール
```

## 設定

環境変数で設定する。`YAK_*` は括弧内のオプションの既定値になり、
オプションを指定した場合はそちらが優先される。

| 環境変数 | 内容 | 未設定時 |
|---|---|---|
| `OPENAI_API_KEY_FOR_YAK` | OpenAI API キー(必須) | エラー |
| `TYPESAFE_API_KEY_FOR_YAK` | TypeSafe API キー。設定するとモード自動判定に判定特化モデル Jev を使う(下記) | Jev を使わない |
| `YAK_MODEL` | 翻訳・辞書用モデル(`--model`) | `gpt-6-luna` |
| `YAK_CLASSIFIER_MODEL` | モード自動判定用モデル(`--classifier-model`) | `gpt-5-nano` |
| `YAK_REASONING_EFFORT` | 翻訳・辞書用モデルの推論の深さ(`--reasoning-effort`) | `none` |
| `YAK_CLASSIFIER_REASONING_EFFORT` | モード自動判定用モデルの推論の深さ(`--classifier-reasoning-effort`) | `minimal` |

## 使い方

```
yak [OPTIONS] [TEXT]
```

| オプション | 説明 |
|---|---|
| `--from/-f LANG` | 原文の言語 |
| `--to/-t LANG` | 訳先の言語 |
| `--dictionary/-d` | 辞書モードを強制(意味・発音・例文) |
| `--translator` | 翻訳モードを強制 |
| `--model/-m MODEL` | 翻訳・辞書用モデル(envvar: `YAK_MODEL`、デフォルト: `gpt-6-luna`) |
| `--classifier-model MODEL` | モード自動判定用モデル(envvar: `YAK_CLASSIFIER_MODEL`、デフォルト: `gpt-5-nano`) |
| `--reasoning-effort/-r EFFORT` | 翻訳・辞書用モデルの推論の深さ(envvar: `YAK_REASONING_EFFORT`、デフォルト: `none`) |
| `--classifier-reasoning-effort EFFORT` | モード自動判定用モデルの推論の深さ(envvar: `YAK_CLASSIFIER_REASONING_EFFORT`、デフォルト: `minimal`) |
| `--no-cache` | キャッシュを読まずに翻訳(結果は保存される) |
| `--clear-cache` | キャッシュを全削除して終了 |
| `--oneline/-1` | 出力を 1 行にする(辞書モードは最初の意味のみ、翻訳モードは改行をスペースに置換) |
| `--json` | 結果を JSON で出力する(下記。対話モードと `--oneline` とは併用不可) |
| `--verbose/-v` | モード自動判定の判定過程を stderr に出す |

言語未指定なら英日ペアとみなし、原文と逆の言語へ翻訳する。

`--reasoning-effort` / `--classifier-reasoning-effort` は推論量を制御する。
深いほど訳文や判定の質は上がるが遅くなる。指定できる値は
`none` / `minimal` / `low` / `medium` / `high` / `xhigh` で、どれを受け付けるかは
モデル依存(gpt-5-nano などの gpt-5 系は `none` 不可(gpt-5.1 系は可)、gpt-6-luna は `minimal` 不可)。
受け付ける値がモデルで違うため、翻訳・辞書用と判定用で別々に指定する。
API のデフォルトは `medium` だが、yak は速度優先でそれぞれのモデルが受け付ける
最も浅い値(翻訳・辞書は `none`、判定は `minimal`)を既定にしている。

モード未指定の場合は入力を判定し、単語・熟語・慣用句などの
「辞書の見出し語」なら辞書モード、文なら翻訳モードで処理する。判定は 3 段構え:

1. 空白を含まないラテン文字 1 語(`citation` など)は API を呼ばず即決
2. `TYPESAFE_API_KEY_FOR_YAK` があれば TypeSafe の判定特化モデル Jev
   (`jev-latest`、noul 確率 ≥0.7 で辞書 / ≤0.3 で翻訳)で判定
3. Jev が使えない・確率が不確実帯のときは OpenAI の軽量モデル
   (`--classifier-model`)で判定

API を使った判定結果はキャッシュされる。

`--verbose` をつけると、どの段が判定したかを stderr に出す
(ヒューリスティクス即決なら `heuristic → ...`、Jev なら
`jev(jev-latest) noul=0.93 → ...`)。何も出ないときは
OpenAI での判定か、キャッシュ済みの結果を使っている
(`--no-cache` で再判定できる)。

```
yak hello                 # → こんにちは
yak -t フランス語 hello      # → bonjour
yak -d cat                # 辞書モード
yak -1 cat                # → 猫 (1 行出力)
echo "hello" | yak        # stdin から
yak                       # 対話モード
```

### JSON 出力

`--json` をつけると結果を 1 行の JSON で出す。`mode` にどちらのモードで処理したかが入り、
残りの項目はモードごとに異なる。

```
$ yak --json hello
{"mode": "translation", "detected_source_language": "English", "translated_text": "こんにちは"}
$ yak --json cat | jq -r '.meanings[0]'
猫
```

辞書モードの項目は `meanings`(意味の配列)、`pronunciation`(`katakana` と `ipa`)、
`examples`(例文の配列)。

### 対話モード

引数なし・端末から起動すると対話モードになる。1 行ごとに翻訳する。

- `!指示` — セッション限定の追加システムプロンプトを追記
- `!` — 追加システムプロンプトをクリア
- `?質問` — 翻訳ではなく質問に回答する(直近のやりとり最大 20 件を文脈として渡す)
- `:d` / `:t` / `:auto` — モードを辞書 / 翻訳 / 自動判定に切り替える
- `:from [言語]` / `:to [言語]` — 原文 / 訳先の言語を指定する(言語を省略すると自動に戻る)
- `:retry` / `:r` — 直前の入力をキャッシュを使わずにやり直す(結果がおかしいとき用)。
  そのときのモード・言語・追加システムプロンプトで実行し、モード判定もやり直す。
  新しい結果でキャッシュは上書きされる
- `:help` — `:` コマンドの一覧を表示
- Ctrl-D / Ctrl-C — 終了

```
yak> hello
こんにちは
yak> ? もっとくだけた訳は?
「やあ」「どうも」など。
yak> :to フランス語
[訳先の言語: フランス語]
yak> hello
bonjour
```

readline による行編集が使える。Ctrl-P / Ctrl-N で履歴を辿り、Ctrl-R で履歴を検索、
Ctrl-A / Ctrl-E で行頭・行末へ移動する。入力履歴は
`platformdirs` の示すユーザー状態ディレクトリ(Linux では `~/.local/state/yak/history`)に
最大 1000 行、パーミッション 600 で保存され、次回以降のセッションでも辿れる。

### キャッシュ

翻訳・辞書・モード判定の結果は `platformdirs` の示すユーザーキャッシュディレクトリ
(Linux では `~/.cache/yak`)に diskcache で永続キャッシュされる
(上限 100MB、TTL なし)。同じ入力・言語・モデル・推論の深さの再実行は API を呼ばない。
