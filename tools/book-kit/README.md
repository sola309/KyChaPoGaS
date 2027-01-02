# book-kit — 本(同人誌)を組む道具

原稿(Markdown)と本の設計(book.yaml)から、ページに組んだ本を作る。画面のプレビューと入稿用の PDF は同じエンジン(`engine/page.html`)を通るので、見た目は 1 つ。**PDF が正本**で、PNG と校正画像は PDF から作る。

アプリでは上のタブの **📖 本** がこの道具の画面(`frontend/src/components/Book/BookStudio.tsx`・API は `backend/app/routers/books.py`)。本は動画ではないので、タイムラインには置かない。 タブは 2026-12-08 に本番へ当てた。当てる前に写しで確かめた手順と道具は `history/staging-1208/`。

## 置き場所

| 物 | 場所 |
|---|---|
| エンジン(組版・見た目・記法) | `tools/book-kit/engine/`(`book-engine.js`・`book.css`・`md.js`・`page.html`) |
| 書き出しと点検 | `tools/book-kit/render.py` |
| 新しい本のひな形 | `tools/book-kit/template/` |
| 本(1 冊 1 フォルダ) | `backend/data/books/<名前>/`(`book.yaml`・章の `.md`・`img/`・書き出し `out/`・保存の履歴 `.history/`) |
| 組版用に直したフォント | `backend/data/fonts/book-kit/`(**配らない**。作り直しは `tools/make_fonts.py`) |

`backend/data/` は git に入らない。本の中身を git で持ちたくなったら、置き場所を相談してから変える。

## 走らせ方(手で)

```
# 書き出し(PDF 3 種・校正画像・点検)。--png で 600dpi グレーの PNG も
backend/.venv/bin/python tools/book-kit/render.py backend/data/books/sample [--png]

# 画面のプレビューだけ(アプリを通さずに見る)
backend/.venv/bin/python tools/book-kit/render.py backend/data/books/sample --serve 8791
```

出る物は `<本>/out/`: `book.pdf`(正本・RGB)・`book_gray.pdf`(グレー)・`book_outline.pdf`(グレー+字をアウトライン化)・`proof/`(見開きの校正画像)・`png/`(`--png` のとき)・`report.json`(点検の結果)。

## 住所の形(アプリと render.py で同じ)

```
…/kit/engine/page.html?book=<名前>[&guides=1][&view=spread][&draft=1]
…/kit/engine/<file>          エンジン
…/kit/fonts/<file>           フォント(book-kit → fonts の順に探す)
…/kit/b/<名前>/book.json     book.yaml を JSON にした物
…/kit/b/<名前>/<file>        原稿と画像
```

アプリでは頭に `/api/books` が付く。エンジンの中の住所はすべて相対なので、どちらでも同じに動く。`view=spread`(見開き)と `guides=1`(仕上がり線)は画面だけの物で、PDF の道では付けない。

アプリのプレビューは `draft=1` を付けて iframe で開く。エンジンは組む前に親へ `{source: 'bookkit', type: 'hello'}` を送り、親が `{source: 'bookstudio', type: 'drafts', files: {'ch01.md': '…'}}` を返すと、そのファイルだけ保存前の中身で組む(返事が 1.5 秒なければ保存済みの原稿で組む)。組み上がると `ready`(点検の報告つき)、失敗すると `error`、見ているページが変わると `page` を親へ送る。親からは `BookKit.goto(ページ番号)` で動かす。

## 原稿の記法

| 書き方 | 出る物 |
|---|---|
| `# 題` | 章の題(1 ファイルに 1 つ・先頭) |
| `> 文`(章の題のすぐ後) | リード |
| `## 題`・`### 題` | 節・小見出し |
| `- `・`1. ` | 箇条書き |
| `![題](img/a.png){w=80% frame=0}` | 図(番号と題が付く。`w` は幅・`frame=0` で枠なし) |
| 表の行の下に `表: 題` | 表(番号と題が付く) |
| ` ```lang 題 ` … ` ``` ` | コード |
| `:::note 題` … `:::` | 囲み(`note`・`warn`・`tip`・`column`) |
| `---` | 改ページ |
| `**太字**`・`` `コード` ``・`[字](url)`・`{漢字\|かんじ}` | 太字・コード・リンク・振り仮名 |
| `[^a]` と `[^a]: 文` | 注(章の終わりにまとめる) |

## エンジンを直すとき

- エンジンは本番からそのまま配られる。壊れた状態で置かない。直したら `render.py` で見本(sample)を刷り、点検がすべて ○ のままか確かめる。
- 長さは mm と Q で書く(px で書かない)。画面の拡大は、アプリが iframe ごと `transform: scale()` で行う(CSS の zoom は組版が変わりうるので使わない)。
- Chromium の PDF 書き出しの癖(Type 3・紙の大きさの丸め・TrimBox・空白や漢字が別の文字コードで書かれる)は `render.py` の `gs_pdf()` と `tools/make_fonts.py` が受け持つ。
