---
日付: 2026-12-05
ステータス: 確定
対象: Cosense（Scrapbox）の kuroma6666 プロジェクト
---

# Scrapbox-custom

Cosense（Scrapbox）で使う UserScript とブックマークレットは [Userscript/](Userscript/) にある。この文書では、別の場所で動いている画像生成サービスの使い方を説明する。

## 目次

- [メモリマップの画像（memmappare）](#メモリマップの画像memmappare)

## メモリマップの画像（memmappare）

memmappare は、Cosense のページに書いた YAML をメモリマップの SVG 画像にする Vercel 上のサービスである。ソースコードはこのリポジトリに無い。描画には [LinkerScope](https://github.com/raulgotor/linkerscope) を使う。

ページに画像リンクと YAML のコードブロックを書く。次は [memmap-test](https://scrapbox.io/kuroma6666/memmap-test) ページの YAML を表示する例である。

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

- `page` には YAML を書いたページの名前を、`file` には `code:` の後に書いた名前を指定する。どちらかが一致しないと「HTTP Error 404」と書かれた画像が表示される。ページ名やコードブロックの名前を変えたら、リンクも直す
- 読めるのは kuroma6666 プロジェクトの公開ページだけである
- 画像は 60 秒キャッシュされるため、YAML の変更が画像に出るまで 1 分ほどかかる

YAML に書けるキー、エラー時の動き、制約は [memmappare 仕様書](docs/memmap-spec.md) にある。旧名の cosense-memmap の URL（`https://cosense-memmap.vercel.app/api/memmap`）で貼ったリンクも、そのまま使える。
