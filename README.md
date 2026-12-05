---
日付: 2026-12-05
ステータス: 確定
対象: Cosense（Scrapbox）の kuroma6666 プロジェクト
---

# Scrapbox-custom

Cosense（Scrapbox）で使う UserScript とブックマークレットは [Userscript/](Userscript/) にある。この文書では、Vercel で動いている画像生成サービスの使い方を説明する。

## 目次

- [メモリマップの画像（memmappare）](#メモリマップの画像memmappare)

## メモリマップの画像（memmappare）

memmappare は、Cosense のページに書いた表か YAML をメモリマップの SVG 画像にする Vercel 上のサービスである。ソースコードは [memmappare/](memmappare/) にある。描画には [LinkerScope](https://github.com/raulgotor/linkerscope) を使う。

ページに画像リンクと表を書く。表のセルは、タブか 2 つ以上の空白で区切る。

```
[https://memmappare.vercel.app/svg?page=<ページ名>&table=memmap#.svg]
table:memmap
 アドレス	サイズ	名前
 0x0000	16KB	ROM
 0x4000	32KB	RAM
 0xC000	16KB	I/O
```

見た目を細かく決めるときは、表の代わりに YAML のコードブロックを書く。次は [memmap-test](https://scrapbox.io/kuroma6666/memmap-test) ページの YAML を表示する例である。

```
[https://memmappare.vercel.app/svg?page=memmap-test&file=memmap.yaml#.svg]
code:memmap.yaml
 size: [500, 460]
 style:
   background: '#fbfbfb'
   fill: '#a9c9ee'
   stroke: '#444444'
   text-fill: '#1a1a1a'
   text-stroke-width: 0
   font-size: 14
   hide-size: true
   hide-name: false
   hide-address: false
 areas:
 - area:
     title: メモリマップの見本
     range: [0x0, 0x10000]
     pos: [140, 60]
     size: [220, 360]
 map:
 - {address: 0x0000, size: 0x4000, id: rom, name: ROM}
 - {address: 0x4000, size: 0x8000, id: ram, name: RAM}
 - {address: 0xC000, size: 0x4000, id: io, name: I/O}
```

- `page` には表や YAML を書いたページの名前を、`table` には `table:` の後に書いた名前を、`file` には `code:` の後に書いた名前を指定する。どれかが一致しないと「HTTP Error 404」と書かれた画像が表示される。ページ名、表の名前、コードブロックの名前を変えたら、リンクも直す
- 読めるのは kuroma6666 プロジェクトの公開ページだけである
- 画像は 60 秒キャッシュされるため、表や YAML の変更が画像に出るまで 1 分ほどかかる

表の列、YAML に書けるキー、エラー時の動き、制約は [memmappare 仕様書](docs/memmap-spec.md) にある。旧名の cosense-memmap の URL（`https://cosense-memmap.vercel.app/api/memmap`）は廃止した。

デプロイは `memmappare/` で `vercel deploy --prod` を実行する。Vercel のプロジェクト名は `cosense-memmap` である。
