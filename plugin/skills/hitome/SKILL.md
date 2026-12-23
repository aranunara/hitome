---
name: hitome
description: このセッションの始まりから今までの経緯を図1枚にして、ブラウザで開く。ユーザーが /hitome(プラグインで入れた場合は /hitome:hitome)と打ったときだけ使う。
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_SKILL_DIR}/scripts/hitome.py" *)
---

# セッションの経緯の図を開く

次のコマンドを、timeout を 600000 にして、1回だけ実行する。

```bash
"${CLAUDE_SKILL_DIR}/scripts/hitome.py" ${CLAUDE_SESSION_ID}
```

- 終了コードが 0 なら、出力の最後の1行だけをそのまま返す。図の内容の説明や要約を加えない。
- 0 以外なら、エラーの内容を伝えて止まる。実行し直さない。
- 会話の記録や、図のファイルを読まない。図は記録のファイルから別のプロセスが作るので、このセッションが読む必要は無い。
