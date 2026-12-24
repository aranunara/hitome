# hitome（/hitome）

Claude Code のセッションの始まりから今までの経緯を、図1枚にしてブラウザで開くスキルです。
中断したセッションに戻ったときに、何の作業を、どう決めながら進めてきて、今どうなっているかを思い出すために使います。

![架空のセッションの図。4つの作業が横の線で並び、人間の選択、選ばなかった案、方針の変更、回答待ちが時刻の順に並ぶ](docs/media/sample.png)

（図は架空のセッションです）

## 図の読み方

- 1行が1つの作業です。左から右へ時刻の順に進みます
- 丸は人間の発言です。大きい丸は、案を選んだか、承認した発言です
- 線は AI の作業です。二重線は、別のペインの AI に渡した部分です
- 右端は今の状態です。人間の回答を待っている作業は赤で示します
- 作業や決定に関わる PR と Issue は、「PR #12」のように番号で示します。押すと GitHub で開き、マウスを重ねると題と状態が出ます
- 丸をクリックするか、← → を押すと、発言の原文を下に表示します。Shift を付けると、すべての発言をたどります

## 必要なもの

- Claude Code（`claude` コマンドが PATH にあり、Claude Opus 5.6 を使えること）
- Python 3.9 以上（追加のパッケージは不要）
- `gh` コマンド（任意。セッションに出てきた PR と Issue の、題、今の状態、マージの時刻を図に入れます。無くても番号は出ます）

動作を確認しているのは macOS です。

「別のペイン」として表示するのは、[Herdr](https://herdr.dev) で起動した Claude Code のセッションだけです。
Herdr を使っていなければ、このセッションの作業だけを表示します。

図にできるのは、人間が対話で使ったセッションだけです。
`claude -p` や Agent SDK で動かしたセッションは、人間の発言が記録に無いので図にできません。

## インストール

Claude Code で次の2つを実行します。

```text
/plugin marketplace add aranunara/hitome
/plugin install hitome@hitome
```

## 使い方

経緯を見たいセッションで、次のように打ちます。

```text
/hitome:hitome
```

- 図ができるとブラウザで開きます
- 同じセッションで打ち直すと、増えた分だけを AI に渡して、同じ図を更新します。何も増えていなければ、AI を呼びません
- `HITOME_NO_OPEN=1` を設定すると、ブラウザで開かずにファイルのパスだけを出します

## 時間と費用

図を作るたびに、`claude -p` で Claude Opus 5.6 を1〜4回呼びます。
打ったコマンドはフックが受け取るので、開いているセッションのモデルは呼びません。
次の値は、2026年12月24日にバージョン 0.2.0 で計測した例です。
費用は API の定価に換算しています。

| 場面 | 発言の数 | 時間 | 費用 |
| --- | --- | --- | --- |
| 初めて作る | 10件 | 19秒 | $0.2 |
| 初めて作る | 13件 | 51秒 | $0.4 |
| 初めて作る | 41件 | 29秒 | $0.4 |
| 初めて作る | 52件 | 56秒 | $0.5 |
| 更新する | 49件 | 23秒 | $0.2 |
| 変化が無い | 10〜52件 | 1〜3秒 | $0 |

時間は、AI が考える量によって同じセッションでも変わります。

## 会話の内容の扱い

- セッションの記録（`~/.claude/projects/` の下）を読み、発言と返答の抜粋を `claude -p` に渡します。`claude` コマンドにログインしているアカウントで送ります
- `gh` には、リポジトリの名前と、セッションに出てきた PR と Issue の番号だけを渡します
- 図と元のデータは `~/.cache/hitome/<セッション ID>/` に保存します。発言の原文を含むので、人に渡すときは内容を確かめてください
- 別のペインを探すため、各セッションの最初の発言を `~/.cache/hitome/heads.json` に、発言の無い記録のファイル名を `no-heads.json` に保存します（Herdr で作業を渡したセッションで使ったときだけ）

## 更新と削除

ターミナルで実行します。
更新したあとは、Claude Code を開き直してください。

```bash
# 更新
claude plugin marketplace update hitome
claude plugin update hitome@hitome

# 削除
claude plugin uninstall hitome@hitome
```

削除しても `~/.cache/hitome/` は残ります。不要なら手で消してください。

## 開発

`plugin/hooks/hooks.json` のフックが、コマンドをモデルに渡す前に受け取り、`plugin/skills/hitome/scripts/hitome.py` を起動します。
フックを使えない環境では、`SKILL.md` の手順で同じスクリプトを起動します。
ファイルは `plugin/skills/hitome/scripts/` にあり、次の順に動きます。

1. `extract.py` が、記録から出来事を取り出す
2. `write_data.py` が、`format.md` を指示にして `claude -p` に図のデータを書かせる
3. `check.py` が、データの書式と、根拠の原文が記録にあるかを検査する
4. `build.py` が、`page.html` にデータを埋め込む

AI を呼ばずに描画だけを確かめるときは、架空のサンプルを使います。

```bash
python3 plugin/skills/hitome/scripts/build.py /tmp/hitome-sample dev/sample/data.json dev/sample/events.json
open /tmp/hitome-sample/index.html
```

## ライセンス

MIT
