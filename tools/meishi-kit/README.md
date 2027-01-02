# meishi-kit — 名刺を作る道具(🪪 名刺 のタブが使う)

中身は `backend/data/meishi/<名前>/`(git の外): `card.yaml`(字・絵・行・QR の行き先)・`img/`・`out/`(書き出し)・`versions/`(残した版)・`.history/`(保存の前の版)。
作りは 2026-12-29 に入稿した v15(`outputs/hp-meishi/meishi-1229/render_card_v15.py`)から写した物。v15 の値の card.yaml で組んだ PDF は、元の v15 と 600dpi で差 0(12/31)。

| 物 | 場所 |
|---|---|
| 組み(画面のプレビューも PDF も同じ HTML) | `card.py`(`page_html(bleed, sides, card, folder, url=…, guides=…, screen=…)`) |
| 書き出し+点検 | `render.py <名刺のフォルダ>` → `out/card_97x61_2p.pdf`(入稿用・塗り足し 3mm・TrimBox/BleedBox・トンボなし・RGB)・`card_97x61_front.pdf`・`card_97x61_back.pdf`・`card_91x55_2p.pdf`・`look_*.png`(300dpi)・`proof_*.png`(赤 = 仕上がり・青 = 安全域)・`report.json` |
| PDF の後処理 | book-kit の `render.py`(`fix_tounicode`・`gs_pdf`・`pdf_fonts`)を読み込む(写して直さない)。gs は 1 回だけ |
| QR | `/opt/Orca/resources/node_modules/qrcode`(MIT・読むだけ)で SVG を作る(誤り訂正 M・余白 4 セル)。点検で 600/300/198dpi の絵にして OpenCV で読む |

点検 = 紙の大きさ(4 つの PDF)・TrimBox・フォントの埋め込み・Type 3 なし・絵の解像度(350ppi 以上)・QR が読めるか。

決まり(名刺のやりとりで分かったこと): 細い枠・札・クリップは地と字を 1 つの SVG で描く/用意した太さのフォントだけ使う(合成の太字・フォントに無い記号は Type 3 になる)/字と QR は仕上がりから 3.6mm(安全域)より内側/意図を説明する文は入れない/新しい絵(VRM → I2I)はタブでは作らない(GPU・素材の確認の関門)。
