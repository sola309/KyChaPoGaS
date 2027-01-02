# KyChaPoGaS backup — プライバシーポリシー / Privacy Policy

## 日本語

この OAuth クライアント(Google Cloud プロジェクト「KyChaPoGaS」のアプリ「KyChaPoGaS backup」)は、開発者本人(sola309)が、自分の制作データの控え(バックアップ)を自分の Google ドライブに置くためだけに、[rclone](https://rclone.org/) から使います。

- 使う権限は `drive.file` だけです(このアプリが作ったファイルだけを読み書きします。ほかのドライブのファイルは見ません)。
- 開発者本人以外の人のデータは扱いません。
- 控えは送る前に手元で暗号化しており、Google ドライブ上の中身は暗号文です。
- データを第三者に渡したり、広告・分析・学習に使ったりしません。
- 問い合わせ先: GitHub の sola309(このリポジトリ)

## English

This OAuth client (app "KyChaPoGaS backup" in the Google Cloud project "KyChaPoGaS") is used only by its developer (sola309), through [rclone](https://rclone.org/), to store encrypted backups of the developer's own project data in the developer's own Google Drive.

- The only scope used is `drive.file` (access limited to files created by this app).
- No data of any other person is collected or processed.
- Backups are encrypted locally before upload; Google Drive only holds ciphertext.
- No data is shared with third parties or used for advertising, analytics, or training.
- Contact: sola309 on GitHub (this repository).
