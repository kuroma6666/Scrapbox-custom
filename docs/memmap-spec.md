---
日付: 2026-12-05
ステータス: 確定
対象: memmappare（旧名 cosense-memmap、Vercel 関数 `/api/memmap`）、LinkerScope コミット ba13813
---

# memmappare 仕様書

この仕組みを初めて使う人と、`api/memmap.py` を直す人のための仕様書である。使い方だけを知りたいときは [README.md](../README.md) を読む。

## 目次

- [結論](#結論)
- [1. 全体の流れ](#1-全体の流れ)
- [2. HTTP の仕様](#2-http-の仕様)
  - [2.1 リクエスト](#21-リクエスト)
  - [2.2 Cosense からの取得](#22-cosense-からの取得)
  - [2.3 応答](#23-応答)
  - [2.4 エラー時の挙動](#24-エラー時の挙動)
  - [2.5 上限と環境変数](#25-上限と環境変数)
  - [2.6 捕まえる例外と捕まえない例外](#26-捕まえる例外と捕まえない例外)
- [3. YAML の仕様](#3-yaml-の仕様)
  - [3.1 最上位のキー](#31-最上位のキー)
  - [3.2 map の項目](#32-map-の項目)
  - [3.3 areas（area の項目）](#33-areasarea-の項目)
  - [3.4 area の section-size と range（絞り込み）](#34-area-の-section-size-と-range絞り込み)
  - [3.5 area の sections（個別の上書き）](#35-area-の-sections個別の上書き)
  - [3.6 flags](#36-flags)
  - [3.7 labels](#37-labels)
  - [3.8 links](#38-links)
  - [3.9 style](#39-style)
  - [3.10 実装にあるが YAML から効かないもの](#310-実装にあるが-yaml-から効かないもの)
- [4. 書き方](#4-書き方)
  - [4.1 最小の例](#41-最小の例)
  - [4.2 応用の例](#42-応用の例)
  - [4.3 Cosense に貼るときの決まり](#43-cosense-に貼るときの決まり)
  - [4.4 表で書く](#44-表で書く)
- [5. 制約と未確認の点](#5-制約と未確認の点)
- [6. 検証の記録](#6-検証の記録)
- [訂正履歴](#訂正履歴)

## 結論

- Cosense のページに書いた表（`table:`）か YAML（`code:` ブロック）を、Vercel 上の関数が取得し、LinkerScope でメモリマップの SVG にして返す。画像リンク 1 本で表示できる。
- 表はアドレス、サイズ、名前の列があれば描ける（[4.4](#44-表で書く)）。見た目を変えるときは YAML を併用する。
- YAML は LinkerScope の `map:`（区間の一覧）と設定（`areas:` など）を 1 ファイルにまとめた形である。最小は `map:` だけで、各区間に `address`、`size`、`id` が必須。
- 関数は失敗しても HTTP 200 で、エラー文を入れた SVG を返す。取得のタイムアウトや切断、子プロセスの起動失敗もエラー文の SVG になる。`api/memmap.py` が捕まえない例外（コードの誤りで起きる `KeyError` など）だけは 200 の SVG にならない（[2.6](#26-捕まえる例外と捕まえない例外)）。
- 実装を読むと、YAML だけで書くとき、`break` フラグは `areas:` を 1 つ以上書かないと失敗する（表では不要）。`sections:` による上書きの `flags:` は、`map:` の `flags` と同じ型（文字列か配列）で書く。`flags` の型を誤ると、描画に失敗するか、追記したフラグが無視される（[3.6](#36-flags)）。
- Cosense の画面での目視、YAML 編集後の更新、Cosense 側の空行の扱いは未確認（[5](#5-制約と未確認の点)）。

確度の表記: `[事実]` は一次情報か手元の描画で確認した。`[推定]` は状況証拠からの推論。`[未確認]` は確認していない。根拠の `file:行` は、ソースのフォルダ [memmappare/](../memmappare/) からの相対パスである。`api/` で始まらない `.py` のパスは `linkerscope/` からの相対パスである。`linkerscope/` は [LinkerScope の ba13813](https://github.com/raulgotor/linkerscope/tree/ba13813088f886cbe8ae96e51700a41dfb4375e3) で読める。根拠に書いた README.md は、改名前のソースに付属していたもので、このリポジトリには無い。「検証」は [6](#6-検証の記録) の番号。

## 1. 全体の流れ

```mermaid
sequenceDiagram
    participant B as ブラウザ（Cosense のページ）
    participant V as Vercel 関数 api/memmap.py
    participant C as Cosense の API
    participant L as LinkerScope（子プロセス）
    B->>V: 画像リンクの URL を GET（page と、table か file）
    V->>C: /api/table か /api/code を GET
    C-->>V: 表の CSV か YAML の本文
    Note over V: 表は YAML の map に変換する
    V->>L: YAML を一時ディレクトリに保存して実行
    L-->>V: SVG
    V-->>B: SVG（Cache-Control は public, max-age=60）
```

- 描画エンジンは OSS の [LinkerScope](https://github.com/raulgotor/linkerscope)（MIT）で、変更せずに同梱している。自作部分は `api/memmap.py` だけである。[事実: README.md「概要」]
- 子プロセスの引数は `linkerscope.py <一時YAML> -c <同じ一時YAML> -o <一時SVG>`。同じファイルを map 入力と設定ファイルの両方に渡すので、`map:` と設定を 1 つの YAML に書ける。[事実: `api/memmap.py:124`]

## 2. HTTP の仕様

### 2.1 リクエスト

| 項目 | 内容 | 根拠 |
|---|---|---|
| URL | `https://memmappare.vercel.app/svg` | 2026-12-05 に curl で確認 |
| 旧 URL | `https://cosense-memmap.vercel.app/api/memmap`。2026-12-05 に廃止し、HTTP 410 を返す | 同上 |
| メソッド | GET のみ処理する（`do_GET` だけ実装） | `api/memmap.py:140` |
| `page` | 必須。Cosense のページ名 | `api/memmap.py:143` |
| `table` | 表の名前（`table:memmap` なら `memmap`）。`file` か `table` のどちらかが必須 | `api/memmap.py:143-147` |
| `file` | コードブロックの名前（`code:memmap.yaml` なら `memmap.yaml`）。`table` と併用すると、設定だけを使う | `api/memmap.py:103-115` |
| 他のパラメータ | 無視する | `api/memmap.py:141` |

- `/svg` は、Vercel のプロジェクトのルーティング規則（`svg`）が `/api/memmap` に割り当てている。規則は `vercel.json` ではなく Vercel 側にあり、再デプロイしても残る。[事実: `vercel routes list`、[vercel routes の文書](https://vercel.com/docs/cli/routes)]
- `page` が無いか、`file` と `table` の両方が無いとき（値が空のときを含む）は、`page と、file か table を指定してください` のエラー SVG を返す。[事実: `api/memmap.py:143-147`]
- `page` はページ名と一致させる。違うと Cosense が 404 を返し、`エラー: HTTP Error 404: Not Found` のエラー SVG になる（memmap-test で実際に起きた）。[事実: README.md「使い方」]

### 2.2 Cosense からの取得

- 取得 URL: YAML は `https://scrapbox.io/api/code/<プロジェクト>/<ページ>/<ファイル>`、表は `https://scrapbox.io/api/table/<プロジェクト>/<ページ>/<表の名前>.csv`。[事実: `api/memmap.py:40-41,107`]
- プロジェクトは環境変数 `COSENSE_PROJECT`、未設定なら `kuroma6666`。[事実: `api/memmap.py:23`]
- ページ名は、空白を `_` に置き換えてから URL エンコードする（`safe=""` なので `/` も `%2F` になる）。ファイル名は URL エンコードのみ。[事実: `api/memmap.py:41`。検証 1 で `a b` が `a_b`、`日本語/x` が `%E6%97%A5%E6%9C%AC%E8%AA%9E%2Fx` になることを確認]
- リクエストヘッダは `User-Agent: cosense-memmap/1.0` のみ。認証は付けない。[事実: `api/memmap.py:42`]
- Cosense の応答は YAML が `content-type: text/plain` で、コードブロックの先頭のインデントを除いた本文が返る。表は `text/csv` で、先頭に BOM が付く。[事実: 公開ページに対する curl の応答]

### 2.3 応答

成功時もエラー時も、同じヘッダで HTTP 200 を返す。

| ヘッダ | 値 | 根拠 |
|---|---|---|
| ステータス | 200 | `api/memmap.py:153` |
| Content-Type | `image/svg+xml; charset=utf-8` | `api/memmap.py:154` |
| Content-Security-Policy | `default-src 'none'; style-src 'unsafe-inline'` | `api/memmap.py:155` |
| Cache-Control | `public, max-age=60` | `api/memmap.py:156` |
| Content-Length | 本文のバイト数 | `api/memmap.py:157` |

- キャッシュ: 応答は 60 秒キャッシュされる。YAML を編集しても、反映までに最大 60 秒かかる。Vercel の CDN にも載る（実際の応答に `x-vercel-cache: HIT`、`age: 56` を確認）。[事実]
- 関数側にキャッシュ無効化の手段（クエリでのバスター等）は実装していない。URL に `page`、`table`、`file` 以外のパラメータを足すとキャッシュキーが変わる可能性があるが、確認していない。[未確認]
- 成功時の本文は、LinkerScope が書いた SVG ファイルそのもの。[事実: `api/memmap.py:129-130`]

### 2.4 エラー時の挙動

エラー時は幅 900、高さ 60 の SVG に、赤字（`#a00`）でメッセージを 1 行入れて返す。メッセージは先頭 160 文字に切り、HTML エスケープする。[事実: `api/memmap.py:133-136`]

200 で返す理由: 画像として読み込まれるため、4xx/5xx にするとブラウザは壊れた画像のアイコンだけを表示し、エラー文を見せられない。[事実: `api/memmap.py:152` のコメント]

```mermaid
flowchart TD
    A["GET /svg"] --> P{"page と、table か file がある"}
    P -- いいえ --> E["エラー文の SVG（HTTP 200）"]
    P -- はい --> F{"表や YAML を取得できた"}
    F -- "いいえ（OSError、HTTPException）" --> E
    F -- はい --> S{"どれも 64 KiB 以下で、表を読み取れた"}
    S -- いいえ --> E
    S -- はい --> T{"8 秒以内に描画が終わった"}
    T -- いいえ --> E
    T -- "起動できない（OSError）" --> E
    T -- はい --> G{"SVG ファイルができた"}
    G -- いいえ --> E
    G -- はい --> O["メモリマップの SVG（HTTP 200）"]
```

| 原因 | 表示するメッセージ | 根拠 |
|---|---|---|
| `page` が無い、または `file` と `table` の両方が無い | `page と、file か table を指定してください` | `api/memmap.py:144-147` |
| 取得に失敗（404、ネットワーク断、応答待ちのタイムアウト、接続の切断、本文の途切れ） | `エラー: <例外の文字列>`（例: `HTTP Error 404: Not Found`、`timed out`） | `api/memmap.py:150-151` |
| YAML か表が 64 KiB を超える | `エラー: YAML が大きすぎます（上限 64 KiB）`（表なら「表が」） | `api/memmap.py:44-45,150-151` |
| 表の CSV を読めない（引用符の外に改行文字の `\r` だけがある） | `エラー: 表を読めません: new-line character seen in unquoted field - …` | `api/memmap.py:75-78,150-151` |
| 表の見出しや値を読めない | `エラー: アドレスは 0x で始めてください: 8000` など | `api/memmap.py:59-100,150-151` |
| 表と併用した YAML を読めない | `エラー: YAML を読めません: …`、`エラー: YAML の最上位は「キー: 値」の形で書いてください` | `api/memmap.py:108-113,150-151` |
| 描画が 8 秒を超える | `時間内に描画できませんでした` | `api/memmap.py:148-149` |
| LinkerScope が SVG を作れない | `エラー: <子プロセスの stderr の最終行>` | `api/memmap.py:126-128` |
| 子プロセスを起動できない、一時ディレクトリを作れない | `エラー: <OSError の文字列>` | `api/memmap.py:119,124,150-151` |

- 最後の行は、一時ディレクトリのパスを取り除いたうえで使う。多くは Python の例外の 1 行（例: `KeyError: 'id'`、`TypeError: ...`）になり、どの項目が悪いかの手掛かりが限られる。[事実: 検証 6]
- 子プロセスの終了コードは見ない。SVG ファイルが作られなかったときだけエラーにする。LinkerScope が警告を出して続行する場合（絞り込みで区間が 0 件の area を飛ばすなど）は、エラーにならない。[事実: `api/memmap.py:126`]

### 2.5 上限と環境変数

| 項目 | 値 | 根拠 |
|---|---|---|
| YAML と表の最大サイズ | それぞれ 64 KiB（65536 バイト。超えたら拒否） | `api/memmap.py:25,43-45` |
| Cosense の取得タイムアウト | 8 秒（接続と読み込みの、待ち 1 回ごと） | `api/memmap.py:26,42` |
| 描画（子プロセス）のタイムアウト | 8 秒 | `api/memmap.py:26,125` |
| 関数全体の最大実行時間 | 15 秒（`maxDuration`） | `vercel.json:3` |
| 環境変数 `COSENSE_PROJECT` | 読むプロジェクト。既定 `kuroma6666` | `api/memmap.py:23` |
| 子プロセスへ渡す環境変数 | 親の環境に `PYTHONPATH`（親の `sys.path`）と `PYTHONUTF8=1` を足す | `api/memmap.py:123` |
| 依存パッケージ | `svgwrite==1.4.3`、`PyYAML==6.0.2` | `requirements.txt` |
| フレームワーク指定 | `"framework": null` | `vercel.json:2` |

- 取得は待ちが重なると 8 秒を超え（表と YAML を併用すると 2 回取得する）、描画にも最大 8 秒かかるので、合計は `maxDuration` の 15 秒を超えうる。実際に超えたときの挙動は未確認。[未確認]
- 環境変数は Vercel の設定で変える。コード側に既定値があるので、未設定でも動く。

### 2.6 捕まえる例外と捕まえない例外

`do_GET` が捕まえるのは次の 4 種類であり、どれもエラー文の SVG と HTTP 200 を返す。[事実: `api/memmap.py:148-151`]

| 例外 | 起きうる場面 | 根拠 |
|---|---|---|
| `subprocess.TimeoutExpired` | 描画が 8 秒を超えた | `api/memmap.py:125,148-149` |
| `OSError` | 取得の失敗（`URLError`、`HTTPError` を含む）、応答ヘッダの待ちか本文の読み込み（`r.read`）中のタイムアウト（`TimeoutError`）、接続の切断（`ConnectionResetError` など）、子プロセスの起動失敗、一時ディレクトリの作成失敗 | `URLError` と `TimeoutError` は `OSError` の子クラス（検証 2）。`api/memmap.py:119,124` |
| `http.client.HTTPException` | 本文が途中で切れた（`IncompleteRead`） | `IncompleteRead` は `OSError` の子クラスではない（検証 2） |
| `ValueError` | YAML か表が大きすぎる、表や YAML を読めない（`csv.Error` は `table_to_map` が `ValueError` に包む）、LinkerScope が SVG を作れない | `api/memmap.py:44-45,59-115,126-128` |

`fetch` が `TimeoutError`、`ConnectionResetError`、`IncompleteRead`、`URLError`、`ValueError` を出したときと、表の CSV が `csv.Error` を起こすときに 200 のエラー SVG を返すことは、`test_memmap.py` の `HandlerTest` で確かめている（検証 9。表の CSV の試験は sbc-jrx で追加した）。

これ以外の例外（コードの誤りで起きる `KeyError`、`TypeError` など）は捕まえず、200 のエラー SVG にならない。

- [推定] これらが起きると、Vercel の Python ランタイムが 500 を返し、Cosense の画像は壊れた画像になる。ランタイムの挙動は確認していない。
- 子プロセスの起動失敗などの `OSError` の文字列には、実行環境のパスが入ることがあり、パスはそのまま表示される。`render` の `ValueError` と違い、一時ディレクトリのパスを取り除かない。表示は先頭 160 文字までである（[2.4](#24-エラー時の挙動) の `error_svg`）。

## 3. YAML の仕様

YAML は `yaml.safe_load` で読む。[事実: `linkerscope/map_file_loader.py:43`、`linkerscope/linkerscope.py:126`] 範囲は、LinkerScope のソース（`linkerscope/`）に実装があるキーだけである。実装から意味を決めきれないものは `[未確認]` と書く。

読み込みは 2 回行われる。同じファイルを 1 回目は `map:` の読み込み（`map_file_loader.py`）、2 回目は設定の読み込み（`linkerscope.py`）に使う。

### 3.1 最上位のキー

| キー | 型 | 必須 | 既定値 | 意味 | 根拠 |
|---|---|---|---|---|---|
| `map` | 区間のリスト | 必須 | なし | 描く区間の一覧。無いと `KeyError: 'map'` | `map_file_loader.py:45` |
| `areas` | `- area:` のリスト | 任意 | 無し（1 つの既定 area に全区間を描く） | 表示する領域の定義。複数書くと並べて描く | `linkerscope.py:106-111` |
| `size` | `[幅, 高さ]`（px） | 任意 | `[400, 700]` | SVG 全体の大きさ | `linkerscope.py:139`、`helpers.py:5` |
| `style` | マップ | 任意 | [3.9](#39-style) の既定値 | 全体の見た目 | `linkerscope.py:131-132` |
| `links` | マップ | 任意 | なし | area 間を結ぶ線と帯 | `linkerscope.py:133-138` |

- 上記以外のキー（例: `variables:`）は読まれず、エラーにもならない。YAML のアンカー（`&name`）の置き場として使える。[事実: 検証 5。`linkerscope/` に `variables` を読む実装は無い]
- ファイルが空だと、`map:` が無いので `TypeError: 'NoneType' object is not subscriptable` になる。[事実: 検証 6]
- `size` は SVG の `width` と `height` になる（検証 3）。area の大きさは別で、`areas` の `size` で決める。

### 3.2 map の項目

`map:` の各要素は 1 区間を表す。インラインの書き方 `- {address: 0x0000, size: 0x1000, id: rom, name: ROM}` が使える。

| キー | 型 | 必須 | 既定値 | 意味 | 根拠 |
|---|---|---|---|---|---|
| `address` | 整数（`0x` 付き 16 進可） | 必須 | なし | 区間の先頭アドレス。無いと `KeyError: 'address'` | `map_file_loader.py:46` |
| `size` | 整数 | 必須 | なし | 区間の大きさ（バイト）。無いと `KeyError: 'size'` | `map_file_loader.py:47` |
| `id` | 文字列 | 必須 | なし | 区間の識別子。`sections:` の `names` と `links.sections` が参照する。無いと `KeyError: 'id'` | `map_file_loader.py:48` |
| `name` | 文字列 | 任意 | `id` の値 | 区間の中央に出す名前 | `map_file_loader.py:49`、`map_render.py:470` |
| `flags` | 文字列か配列 | 任意 | `''` | 区間の属性。値は [3.6](#36-flags) | `map_file_loader.py:52` |
| `type` | 文字列 | 任意 | `area` | 読むが、描画に使わない（[3.10](#310-実装にあるが-yaml-から効かないもの)） | `map_file_loader.py:51` |
| `parent` | 文字列 | 任意 | `none` | 読むが、描画に使わない（[3.10](#310-実装にあるが-yaml-から効かないもの)） | `map_file_loader.py:50` |

- `address` と `size` は YAML の整数でなければならない。`0x1000` は YAML が整数として読む。画面には `hex()` で `0x1000` の形（小文字）で出る。[事実: `map_render.py:478,487`。検証 4]
- 区間の描画: 高さは `size` に比例する。上が高いアドレスで、下が低いアドレス。[事実: `map_render.py:494-496`]
- 区間が重なるときの扱いは確認していない。[未確認]

### 3.3 areas（area の項目）

`areas:` は `- area:` の配列で、各 area が 1 つの縦長の図になる。`areas:` を書かないと、全区間を 1 つの既定 area（位置 `[50, 50]`、大きさ `[200, 500]`）に描く。[事実: `linkerscope.py:57-67,106-111`、`helpers.py:6-9`]

```yaml
areas:
  - area:
      title: 全体
      pos: [40, 70]
```

| キー | 型 | 必須 | 既定値 | 意味 | 根拠 |
|---|---|---|---|---|---|
| `title` | 文字列 | 任意 | 空 | 図の上に出す見出し（24px） | `area_view.py:48`、`map_render.py:221-229,451` |
| `pos` | `[x, y]` | 任意 | `[50, 50]` | 図の左上の位置（px） | `area_view.py:35-39` |
| `size` | `[幅, 高さ]` | 任意 | `[200, 500]` | 図の大きさ（px）。高さは表示アドレス範囲に割り付ける。`break` を含む area の幅は、指定にかかわらず 200px になる | `area_view.py:41-45,49,154` |
| `start` | 整数 | 任意 | 絞り込み後の区間の最小アドレス | 表示範囲の下端 | `area_view.py:33` |
| `end` | 整数 | 任意 | 絞り込み後の区間の最大の終端（address + size） | 表示範囲の上端 | `area_view.py:34` |
| `range` | `[最小, 最大]` | 任意 | 絞らない | 区間の絞り込み。[3.4](#34-area-の-section-size-と-range絞り込み) | `linkerscope.py:81,83-84` |
| `section-size` | `[最小, 最大]` | 任意 | 絞らない | 区間の絞り込み。[3.4](#34-area-の-section-size-と-range絞り込み) | `linkerscope.py:80,85-86` |
| `sections` | リスト | 任意 | なし | 区間ごとの上書き。[3.5](#35-area-の-sections個別の上書き) | `area_view.py:99` |
| `labels` | リスト | 任意 | なし | 図の横に出す注記。[3.7](#37-labels) | `area_view.py:47` |
| `style` | マップ | 任意 | 全体の style | この area だけの見た目。[3.9](#39-style) | `linkerscope.py:99-100` |

- 各 area は、他の area と重ならないように `pos` を自分で指定する。複数 area を既定の `pos` のまま書くと同じ位置に重なる。[推定: 既定値が固定のため。重なりの描画は未確認]
- `start`/`end` と `range` は別物である。`range` は「どの区間を載せるか」を絞り、`start`/`end` は「縦軸をどのアドレス範囲に割り付けるか」を決める。`start`/`end` を省くと、絞り込み後の区間の範囲に合わせる。[事実: `area_view.py:33-34`]
- `areas` に書いた area の絞り込みで区間が 0 件になると、その area は警告を出して描かれない。全 area が 0 件でもエラーにならず、枠のない空の SVG になる。[事実: `linkerscope.py:89-93`。検証 4 の `err_empty_filter`]

### 3.4 area の section-size と range（絞り込み）

`range` と `section-size` は、その area に載せる区間を選ぶ。どちらも要素 1 個の配列にできる（最小だけ指定）。[事実: `helpers.py:12-22` の `safe_element_list_get` が、無い要素を `None`（制限なし）にする]

| キー | 条件（区間が残る条件） | 根拠 |
|---|---|---|
| `range: [a, b]` | `address >= a` かつ `address + size <= b`（区間全体が範囲内） | `sections.py:58-65` |
| `section-size: [a, b]` | `size > a` かつ `size < b`（境界値を含まない） | `sections.py:50-56` |

- `section-size: [0x2000]` は「size が 0x2000 より大きい区間」だけを残す。ちょうど 0x2000 の区間は残らない。[事実: 検証 4 の `areas_secsize` で、size 0x8000 の区間だけが残った]
- `range` は、範囲にまたがる区間を残さない。[事実: `sections.py:58-65` のコード。端をまたぐ区間での描画は未実施]

### 3.5 area の sections（個別の上書き）

`sections:` は、その area に載る特定の区間の見た目と属性を上書きする。

```yaml
areas:
  - area:
      sections:
        - names: [ram]
          style: {fill: '#ff0000'}
          flags: grows-up
```

| キー | 型 | 必須 | 既定値 | 意味 | 根拠 |
|---|---|---|---|---|---|
| `names` | `id` のリスト | 必須（無いと何も上書きしない） | `[]` | 対象の区間。`map` の `id` と一致するもの | `area_view.py:108,115-116` |
| `style` | マップ | 任意 | area の style | その区間だけの見た目 | `area_view.py:118` |
| `address` | 整数 | 任意 | 元の値 | 区間の先頭アドレスを置き換える | `area_view.py:119` |
| `size` | 整数 | 任意 | 元の値 | 区間の大きさを置き換える | `area_view.py:121` |
| `type` | 文字列 | 任意 | 元の値 | 置き換える。描画には使わない | `area_view.py:120` |
| `flags` | 文字列か配列 | 任意 | 元の値 | 元の flags に**追記**する（置換ではない） | `area_view.py:123` |

- `names` に、`map` に無い `id` を書いても何も起きない。[事実: `area_view.py:115-116`]
- 上書きは、絞り込み（[3.4](#34-area-の-section-size-と-range絞り込み)）の後に、その area の区間へ適用する。絞り込みは上書き前の `address` と `size` で行う。[事実: `linkerscope.py:83-87`、`area_view.py:163`]
- 区間のオブジェクトは area 間で複製される（`copy.deepcopy`）ので、ある area の上書きは別の area に影響しない。[事実: `linkerscope.py:83`]
- `address` と `size` の上書きは、検証 4 の `sec_addr` で、`size: 0x2000` が反映され、画面に `0x2000` と出ることを確認した。

### 3.6 flags

`flags` は文字列か配列で、次の語を含むかを `in` で判定する。[事実: `section.py:31-41`]

| 語 | 意味 | 根拠 |
|---|---|---|
| `break` | 区間を「省略表示」に置き換える。高さは `break-size`（既定 20px）に縮み、名前などは出さない。他の区間の高さは残りの領域に再配分される | `section.py:37-38`、`area_view.py:169-229`、`map_render.py:498-499` |
| `hidden` | 区間を描かない | `section.py:40-41`、`map_render.py:131-132` |
| `grows-up` | 区間の上端に上向きの矢印を描く | `section.py:31-32`、`map_render.py:266-267` |
| `grows-down` | 区間の下端に下向きの矢印を描く | `section.py:34-35`、`map_render.py:268-269` |

書き方の制約（検証で確認）:

1. **`break` は `areas:` を 1 つ以上書かないと失敗する。** `areas:` が無い既定 area では、`TypeError: list indices must be integers or slices, not str` になる。既定 area の設定が空のリストで、分割の処理が辞書として扱うため。[事実: `area_view.py:25,153-157`。検証 6]
2. **`map:` の `flags` が文字列なら、`sections:` の `flags` も文字列で書く。配列なら配列で書く。** `map:` が文字列で `sections:` が配列だと `TypeError: can only concatenate str (not "list") to str` になる。`map:` に `flags` を書かなかった区間の既定値は文字列 `''` なので、その区間に `sections:` で配列の `flags` を足すと失敗する。[事実: `map_file_loader.py:52`、`area_view.py:123`。検証 6]
3. `map:` が配列で `sections:` が文字列のときは、配列に 1 文字ずつ追記され、`grows-up` などが判定に掛からなくなる。描画は失敗しない。[事実: 検証 8]
4. 文字列の `flags` は部分一致で判定される（`hidden` を含む文字列なら `hidden` 扱い）。語を区切る規則は無い。複数書くときは配列が安全である。[事実: `section.py:34` などの `in` 判定]
5. 載る区間が `break` 1 つだけの area は、`IndexError: list index out of range` で失敗する。[事実: 検証 8]

`break` の見た目は style の `break-type` で選ぶ（[3.9](#39-style)）。

### 3.7 labels

`labels:` は、area の図の左右に、アドレスを指す線と文字を描く。area のキーである（最上位ではない）。[事実: `area_view.py:47`]

```yaml
labels:
  - {address: 0x1000, text: 境界, length: 30, side: left, directions: [out]}
```

| キー | 型 | 必須 | 既定値 | 意味 | 根拠 |
|---|---|---|---|---|---|
| `address` | 整数 | 任意 | 0 | 線を引くアドレス。表示中の区間に含まれないと描かれない | `labels.py:53`、`map_render.py:172` |
| `text` | 文字列 | 任意 | `Label` | 線の端に出す文字 | `labels.py:54`、`map_render.py:643-646` |
| `length` | 数値（px） | 任意 | 20 | 線の長さ | `labels.py:55`、`map_render.py:610` |
| `side` | `right` か `left` | 任意 | `right` | 線を出す側。`right` 以外は線を左に出す。`left` 以外の値では `out` の矢印の向きが逆になる | `labels.py:57`、`map_render.py:599-607,612-626` |
| `directions` | `in`/`out` の配列、または 1 語の文字列 | 任意 | `[]`（矢印なし） | 矢印の向き。`in` は図に向かう、`out` は図から離れる | `labels.py:56`、`map_render.py:612-641` |
| `style` | マップ | 任意 | area の style | 線の色や文字の見た目 | `labels.py:29` |

- `labels` の要素に他のキーを書くと、そのまま属性として付くが、描画で読まれない。[事実: `labels.py:32-33`]
- `address` が表示中の区間（`start`〜`end` ではなく、その area に載った区間）の範囲内にあるときだけ描く。範囲外は黙って描かない。[事実: `map_render.py:172`、`sections.py:38-42`]
- `break` 区間で分割された area では、ラベルはアドレスを含む部分にだけ描かれる。[事実: `map_render.py:166-173`]
- `directions` に `in`/`out` 以外を書くと警告を出して無視する。[事実: `map_render.py:630-632`]
- 検証 4 の `labels2` で、`text` が SVG に出ること、破線の線が引かれることを確認した。

### 3.8 links

`links:` は、先頭の area（左の図）と 2 番目以降の area（右の図）を線や帯で結ぶ。2 つ以上の area が前提である。[事実: `map_render.py:145,658`、`linkerscope.py:133-138`]

```yaml
links:
  addresses: [0x1000]
  sections: [[rom, ram]]
  style: {fill: yellow, opacity: 0.5}
```

| キー | 型 | 必須 | 既定値 | 意味 | 根拠 |
|---|---|---|---|---|---|
| `addresses` | 整数のリスト | 任意 | `[]` | 指定アドレスの位置で、左の図から右の図へ線を引く | `links.py:19,36-40`、`map_render.py:197-201,655-679` |
| `sections` | リスト | 任意 | `[]` | 帯を描く区間。要素は `id` の文字列（その区間）か、`[先頭の id, 末尾の id]`（2 つの区間にまたがる範囲） | `links.py:20,42-56`、`map_render.py:36-103` |
| `style` | マップ | 任意 | 既定の style | 線と帯の見た目 | `linkerscope.py:134-138` |

- 帯の `fill` と `opacity`、線の `stroke` と `stroke-width` が `style` で効く。[事実: `map_render.py:554-558,666-667`。検証 4 の `links`]
- 整数以外の `addresses`、長さが 2 でない配列、文字列以外を含む配列は、警告を出して捨てる。[事実: `links.py:36-56`]
- 2 つ以上を同時に捨てるとき、リストを走査しながら削除するため、隣の要素を飛ばす不具合が実装にある。不正な値は 1 つずつ直す。[事実: `links.py:36-40,42-56` の `remove` をループ内で呼ぶ実装。挙動の検証はしていない]
- 先頭の area に `break` があると、線と帯の左端が区間の位置とずれる。`break` は 2 番目以降の area で使う。[事実: `map_render.py:512-517`。検証 8]
- 帯の両端が、左の図と右の図の表示範囲に収まらないときは、警告を出して描かない。[事実: `map_render.py:146-160`]
- `links:` を書かない、または `addresses`/`sections` が空なら、何も描かない。[事実: 検証 4 の `links`、`lk0`]

### 3.9 style

`style:` は最上位、area、`sections:` の要素、`labels:` の要素、`links:` に書ける。優先は、狭い指定が広い指定を上書きする。`links.style` は既定値の上に重ね、最上位の `style:` は引き継がない。[事実: `linkerscope.py:99-100,130-138`、`area_view.py:96,118`、`labels.py:29`]

キー名はハイフン区切りで書く（内部でアンダースコアに変換）。[事実: `style.py:36`]

| キー | 既定値 | 意味と使われる場所 | 根拠 |
|---|---|---|---|
| `background` | `white` | 全体の背景と、各 area の枠の塗り | `style.py:68`、`map_render.py:203-207,275` |
| `fill` | `lightgrey` | 区間の塗り。帯の塗りにも使う | `style.py:83`、`map_render.py:281,556` |
| `stroke` | `black` | 区間・枠・線の色 | `style.py:69` |
| `stroke-width` | 1 | 区間・枠・線の太さ | `style.py:70` |
| `stroke-dasharray` | `3,2` | ラベルの線の破線パターン。`0` で実線にできる | `style.py:86`、`map_render.py:650` |
| `font-size` | 16 | 名前とアドレスの文字の大きさ（title は 24px、サイズ表示は 12px で固定） | `style.py:73`、`map_render.py:450-455` |
| `font-type` | `Helvetica` | font-family。複数の候補をカンマ区切りで書ける | `style.py:74`、`map_render.py:464` |
| `text-fill` | `black` | 文字の塗り | `style.py:80` |
| `text-stroke` | `black` | 文字の縁の色 | `style.py:79` |
| `text-stroke-width` | 0 | 文字の縁の太さ | `style.py:81` |
| `hide-name` | `auto` | 区間の名前を隠すか。`true`/`yes` で隠す、`false`/`no` で出す、`auto` は区間の高さが 20px 未満なら隠す | `style.py:88-90`、`section.py:43-52` |
| `hide-address` | `auto` | 区間のアドレスを隠すか。値は上と同じ | 同上 |
| `hide-size` | `auto` | 区間の大きさを隠すか。値は上と同じ | 同上 |
| `break-type` | `≈` | `break` 区間の絵。`/`（斜線）、`≈`（二重の波）、`'~'`（波。引用符が無いと YAML の null になり、既定の `≈` で描かれる）、`...`（点） | `style.py:63`、`map_render.py:434-441` |
| `break-size` | 20 | `break` 区間の高さ（px）。最上位か area の `style` に書く。`sections:` の `style` に書いても効かない | `style.py:64`、`area_view.py:173` |
| `growth-arrow-size` | 1 | `grows-up`/`grows-down` の矢印の倍率 | `style.py:66`、`map_render.py:239` |
| `growth-arrow-fill` | `white` | 同、矢印の塗り | `style.py:84`、`map_render.py:264` |
| `growth-arrow-stroke` | `black` | 同、矢印の縁 | `style.py:85`、`map_render.py:262` |
| `weight` | 2 | ラベルの矢印の頭の大きさの倍率 | `style.py:87`、`map_render.py:570-571` |
| `opacity` | 1 | `links.sections` の帯の透明度（0〜1）。他には使わない | `style.py:77`、`map_render.py:558` |

- `hide-*` の値は YAML の真偽値（`true`、`yes`、`false`、`no`）か、文字列の `auto` を書く。内部では文字列化して `True`/`yes`、`False`/`no` と比べる。[事実: `section.py:43-46`。PyYAML は `yes` を真偽値 True として読む（検証 2）]
- `break-type` に上の 4 種以外を書くと、`AttributeError: 'NoneType' object has no attribute 'elementname'` で描画に失敗する。[事実: 検証 8]
- 未知のキーを `style:` に書くと属性として付くだけで、描画では読まれない。エラーにならない。[事実: `style.py:35-36`]

### 3.10 実装にあるが YAML から効かないもの

| 項目 | 状態 | 根拠 |
|---|---|---|
| `map:` の `type`、`parent` | 読んで保持するだけで、描画のどこでも参照しない。`Sections.filter_type`/`filter_parent` は存在しない属性を参照しており、呼ばれてもいない | `section.py:20-21`、`sections.py:67-73`、検索で他に参照なし |
| style の `size` | 既定値 2 を持つが、参照する箇所が無い | `style.py:71`（`style.size` を読むコードなし） |
| `.map`（GNU ld のマップ）入力 | `linkerscope.py` は対応するが、関数は `.yaml` の名前の一時ファイルしか渡さないので使えない | `map_file_loader.py:19-27`、`api/memmap.py:120` |
| LinkerScope の `--convert` | 関数は渡さない | `api/memmap.py:124` |

## 4. 書き方

### 4.1 最小の例

`map:` だけで描ける。アドレスは仮の値である。

```yaml
map:
  - {address: 0x0000, size: 0x1000, id: rom, name: ROM}
  - {address: 0x1000, size: 0x1000, id: ram, name: RAM}
```

- [事実] 検証 7 で、この YAML から SVG が出て、`ROM`、`0x0`、`0x1000`、`RAM` の文字が入ることを確認した。

画像のリンク（ページ名と `file` を、実際のページ名とコードブロック名に合わせる）:

```
[https://memmappare.vercel.app/svg?page=<ページ名をURLエンコード>&file=memmap.yaml#.svg]
```

### 4.2 応用の例

2 つの area、ラベル、`break`、`grows-up`、帯を使う。アドレスは仮の値である。

```yaml
size: [700, 600]
style:
  fill: '#a9c9ee'
  hide-size: true
map:
  - {address: 0x0000, size: 0x1000, id: rom, name: ROM}
  - {address: 0x1000, size: 0x1000, id: ram, name: RAM, flags: grows-up}
  - {address: 0x2000, size: 0x8000, id: gap, name: GAP, flags: break}
  - {address: 0xA000, size: 0x1000, id: io, name: IO}
areas:
  - area:
      title: 下位
      range: [0x0, 0x2000]
      pos: [90, 70]
      size: [200, 400]
      labels:
        - {address: 0x1000, text: 境界, length: 30, side: left, directions: [out]}
  - area:
      title: 全体
      pos: [400, 70]
      size: [200, 400]
links:
  sections: [[rom, ram]]
  style: {fill: yellow, opacity: 0.5}
```

- [事実] 検証 8 で、この YAML を描画した画像を目視し、帯が左右の図の ROM と RAM の範囲に重なることを確認した。

### 4.3 Cosense に貼るときの決まり

- コードブロックは `code:<ファイル名>` の行で始め、本文の各行の先頭に半角空白 1 つを付ける。`file=` にはこの `<ファイル名>` を書く（例: `code:memmap.yaml` なら `file=memmap.yaml`）。[事実: Cosense の記法。memmap-test がこの形で描画できている]
- 本文の各行の先頭の空白は、取得する本文では取り除かれる。[事実: memmap-test に対する curl の応答で、`size:` や `areas:` が行頭から始まる] YAML の階層を表す相対インデントが残ることは、memmap-test が描画できていることからの推定である。[推定: 入れ子のキー（`style:` 配下）が字下げされた応答は確認したが、元ページの空白数との対応は未確認]
- 空行を入れない。Cosense は空行でコードブロックを終えると想定している。[未確認: Cosense が空行をコードブロックの終端として扱うか、本文に空行を含めて返すかは確かめていない。YAML としては空行があっても読める（検証 5）]
- インデントは空白のみ。タブは YAML が許さず、`map.yaml` の読み込みでエラーになる。[事実: 検証 6]
- コメント（`#`）は使える。[事実: 検証 5]
- 箇条書きの中に置くときは、`code:` の行と同じ階層に置き、中身をその 1 段下げる。行頭に置いて、後続の箇条書きを巻き込まないようにする。
- 文字コードは UTF-8。関数は子プロセスに `PYTHONUTF8=1` を渡し、YAML は UTF-8 で読む。日本語の `title` や `name` が使える。[事実: `api/memmap.py:123`、`map_file_loader.py:42`。検証 7]
- YAML を編集した後は、反映に最大 60 秒かかる（[2.3](#23-応答)）。

### 4.4 表で書く

Cosense の表に領域を書き、`table=` に表の名前を指定する。表のセルはタブで区切る。行の順序は問わない。

```
[https://memmappare.vercel.app/svg?page=<ページ名をURLエンコード>&table=memmap#.svg]
table:memmap
 アドレス	サイズ	名前	フラグ	備考
 0x00000000	64KB	ROM		起動コード
 0x00010000	32KB	RAM	grows-up
 0x00018000	0xFFE8000	空き	break
 0x10000000	32KB	IO		UART など
```

| 列 | 使える見出し | 必須 | 書き方 |
|---|---|---|---|
| 先頭アドレス | `アドレス`、`開始`、`address`、`start` | 必須 | `0x` で始まる 16 進。`0` も可。`0x` の無い `8000` はエラーになる |
| サイズ | `サイズ`、`size` | `終了` が無ければ必須 | 10 進、`0x` の 16 進、`64KB`、`1M`、`2GiB`。単位は 1024 倍ずつ |
| 終了アドレス | `終了`、`end` | `サイズ` が無ければ必須 | 領域の最後のアドレス（`0x3FFF` なら、そのアドレスを含む）。`サイズ` もある行では使わない |
| 名前 | `名前`、`領域`、`name` | 見出しは必須 | 図に出す名前。`id` も同じ値になる。空のセルは先頭アドレスになる |
| フラグ | `フラグ`、`flags` | 任意 | [3.6](#36-flags) の語。複数は空白で区切る |

- タブが無い行は、2 つ以上続く空白で列に分ける（別のエディタやチャットから貼ると、タブが空白に変わるため）。この場合、空のセルは詰まって右の列の値が入るので、途中のセルを空にするときはタブで区切る。空白が 1 つだけの箇所は列に分けない。
- 上に無い見出しの列（`備考` など）は読まない。`フラグ` の列にある、[3.6](#36-flags) に無い語は無視する。英字の見出しは大文字でもよい。
- セル全体を囲む `[ ]`、`[[ ]]`、バッククォートは取り除く。`UART[0]` のような名前の一部の括弧は残す。
- アドレスが離れた領域の間には、`break` の行を入れる。入れないと各領域の高さが 20px 未満になり、名前が隠れることがある（[3.9](#39-style) の `hide-name`）。
- 図の見出しは表の名前になる。`break` も YAML なしで使える。
- 大きさや色を変えるときは、`&file=memmap.yaml` を足し、[3.1](#31-最上位のキー) の `map` 以外のキーを YAML に書く。YAML に `map:` があっても、表の内容を使う。`areas:` を書くと、図の見出しも YAML の指定になる。
- [事実: `api/memmap.py:27-115`、`test_memmap.py`。表の取得は公開ページの表で確かめた]

## 5. 制約と未確認の点

制約:

- 読むプロジェクトは `kuroma6666` に固定する。環境変数 `COSENSE_PROJECT` で変えられるが、外さない。[事実: README.md「使い方」、`api/memmap.py:23`]
- 公開プロジェクトのページだけを読める。認証は付けない。非公開ページは 404 になる。[事実: README.md、`api/memmap.py:42`]
- Vercel は Hobby プランのまま使う。有料プランにしない。[事実: README.md「使い方」]
- 1 回の描画は YAML 64 KiB 以下、8 秒以内。
- YAML だけで書くとき、`break` は `areas:` が前提。`sections:` の `flags` は元の型に合わせる（[3.6](#36-flags)）。
- `kuroma6666` は公開のため、貼った YAML は公開になる。この仕様書の例は仮の値だけを使っている。

未確認の点:

| ID | 内容 | 確かめ方 |
|---|---|---|
| U1 | Cosense の画面で図が表示されること | memmap-test の画像リンクが [2.1](#21-リクエスト) の URL であることを確かめてから、ユーザーがページを目視する。curl では SVG を確認済み |
| U2 | YAML を直した後に図が変わること | U1 の後に行う。memmap-test の `name: RAM` を `SRAM` に変え、1 分以上たってから再読み込みする。ページの編集はユーザーが行う。手元の描画では、名前の変更が SVG に出ることを確認済み（検証 4 の `rename`） |
| U3 | Cosense のコードブロックで空行がどう扱われるか | 空行を入れたページを作り、`/api/code/...` の応答を見る |
| U4 | [2.6](#26-捕まえる例外と捕まえない例外) の捕まえない例外（コードの誤りによるもの）が起きたときの応答（500 か） | 実機で起こすのは難しい。ランタイムの仕様を調べる |
| U5 | 取得と描画が合計で 15 秒を超えたときの挙動 | 同上 |
| U6 | 区間が重なるとき、area が重なるときの描画 | 重なる YAML を描画して SVG を見る |

## 6. 検証の記録

実施: 2026-12-05。環境は Python 3.10.2 の venv（`svgwrite` 1.4.3、`PyYAML` 6.0.2）。`PYTHONDONTWRITEBYTECODE=1` で `api/memmap.py` の `render()` を呼んだ。コードは変更していない。YAML は仮のアドレスで作り、SVG を一時フォルダに出した。デプロイと Cosense への書き込みはしていない。

| No | 内容 | 結果 |
|---|---|---|
| 1 | URL の組み立て（`api/memmap.py:40-41` と同じ式） | `a b` は `a_b`、`日本語/x` は `%E6%97%A5%E6%9C%AC%E8%AA%9E%2Fx` |
| 2 | 例外クラスの継承 | `TimeoutError`、`IncompleteRead`、`ConnectionResetError` は `URLError` の子ではない。`URLError` は `OSError` の子。`TimeoutError` と `ConnectionResetError` は `OSError` の子で、`IncompleteRead` は `OSError` の子ではない（`HTTPException` の子。sbc-njz で追記）。PyYAML は `yes` を `True` として読む |
| 3 | 最上位 `size: [800, 900]` | SVG が `width="800" height="900"`。既定は 400 x 700 |
| 4 | 主なキーの描画 | 下表 |
| 5 | 未知の最上位キー、コメント、空行、CRLF | すべて描画できた |
| 6 | 異常系 | `id` 欠落は `KeyError: 'id'`、`map` 無しは `KeyError: 'map'`、空ファイルは `TypeError: 'NoneType' ...`、構文エラーは YAML のエラー位置、タブインデントは YAML のエラー。`areas` 無しの `break` は `TypeError: list indices ...`。`flags` の型の食い違いは `TypeError: can only concatenate ...` |
| 7 | 最小の例（4.1）と、訂正前の応用の例（4.2） | どちらも SVG が出た。文字と帯の色が入る |
| 8 | 応用の例（4.2）の目視、`break-type`、`break-size`、`flags` の型の組み合わせ、`labels` の `side` | Linux の Python 3.12 と LinkerScope ba13813 で描画した。`~` は引用符が無いと `≈` と同じ図になった。`map:` が配列で `sections:` が文字列のとき、追記した `grows-up` の矢印は出なかった |
| 9 | `fetch` が `TimeoutError`、`ConnectionResetError`、`IncompleteRead`、`URLError`、`ValueError` を出したときの `do_GET`（`test_memmap.py` の `HandlerTest`。sbc-njz で `except` を広げた後に実施） | どれも HTTP 200、`image/svg+xml`、`エラー: ` を含む SVG。広げる前のコードでは `TimeoutError`、`ConnectionResetError`、`IncompleteRead` の 3 つで例外が `do_GET` の外に出た。sbc-jrx で、表の CSV が `csv.Error` を起こす試験（`b"a\rb\tc\n"`）を足した。`ValueError` に包む前のコード（55d44dd）では `_csv.Error` が `do_GET` の外に出て、包んだ後は 200 の `エラー: 表を読めません` の SVG になった |

検証 4 の詳細（基準は 4 区間の YAML。変更した値が SVG に反映されたかを見た）:

| 項目 | 変更 | 結果 |
|---|---|---|
| `name` | `RAM` を `SRAM` | 文字が `SRAM` に変わった |
| `size`（map） | 0x8000 を 0x4000 | サイズ表示が `0x4000` に変わった |
| `areas` | 2 つの area（`range: [0x0, 0x2000]` を含む） | 見出し `ALL`、`LOW` が出た。2 つ目は区間 2 つだけ |
| `section-size: [0x2000]` | size が大きい区間に絞る | size 0x8000 の区間だけが残った |
| `section-size: [0x800, 0x2000]` | 範囲内に絞る | 0x1000 の 3 区間が残り、0x8000 は消えた |
| 絞り込みで 0 件 | `section-size: [0x100000]` | エラーにならず、枠のない空に近い SVG（321 バイト） |
| `sections:` の上書き | `names: [ram]`、`fill: '#ff0000'`、`flags: grows-up` | 赤の塗りが出て、矢印の polyline が 1 つ増えた |
| `sections:` の `size`、`type` | `size: 0x2000` | サイズ表示が 0x2000 に変わった |
| `labels` | `address: 0x1000`、`text: LBLX`、`side: left`、`directions: [out]` | `LBLX` と破線が出た |
| 全体 `style` | `fill`、`background`、`font-size: 20` | 3 つとも SVG に出た |
| area の `style` | `fill: '#123456'` | SVG に出た |
| `flags: hidden` | IO 区間 | IO の文字が消えた |
| `flags: [grows-up, grows-down]` | RAM 区間 | 矢印が描かれた |
| `flags: break`（`areas` あり） | GAP 区間 | 描画できた。`break-type` が `...` なら円 3 つ、`~` なら波の polyline |
| `flags: break`（`areas` 無し、文字列・配列とも） | GAP 区間 | `TypeError`（エラー SVG になる） |
| `hide-name`/`hide-address`/`hide-size` | `true` | 3 つとも `true` で文字が 0 個。1 つだけ `true`/`yes` にすると、その種類の 4 個（4 区間分）が消えた |
| `hide-*: auto` | area の高さを 60 に縮める | 文字が減った（高さ 20px 未満の区間で隠れる） |
| `links` | `addresses`、`sections`、`style: {fill: yellow}` | 線（`hlines`）と帯（`yellow`）が出た。`links` を書かないと出ない |
| 空行 | map の行の間に空行 | YAML としては描画できた |

## 訂正履歴

2026-12-05:

| 箇所 | 訂正前 | 訂正の理由 |
|---|---|---|
| 4.2 | 先頭の area に `break` を置いた例 | 帯が区間の位置とずれ、ラベルが図の外に出る |
| 3.3 の `size` | `break` を含む area の幅が 200px になることの記載なし | 指定した幅が使われない |
| 3.6、結論 | `flags` の型を混ぜると必ず失敗する | `map:` が配列なら失敗せず、追記したフラグが無視される |
| 3.7 の `address` | 必須 | 省略すると 0 になる |
| 3.9 の `break-type` | `~` を引用符なしで記載。4 種以外の値の挙動は未確認（U7） | 引用符なしの `~` は null になる。4 種以外は描画に失敗する |
| 2.5 | 取得のタイムアウトは接続時だけ | 2.6 の「読み込み中のタイムアウト」と矛盾する |
| 2.6 | 読み込み中のタイムアウトと切断だけを記載 | 応答ヘッダを待つ間のタイムアウトと切断も捕まえない |
| 3.7 の `side` | `right` 以外はすべて左として扱う | `left` 以外の値では矢印の向きが逆になる |
| 3.9 の `break-size` | 書ける場所の記載なし | `sections:` の `style` では効かない |
| 6 の `hide-*` | 文字が 3 個消えた | 4 区間なので 4 個消える |
| 2.6 の最後の箇条書き | `OSError` の文字列にパスが入ることに続けて「先頭 160 文字に切って表示する」と記載 | 160 文字に切ってもパスは消えず、緩和策のように読める（sbc-jrx） |
| 2.6、2.4、結論 | `TimeoutError`、切断、`IncompleteRead`、子プロセスの起動失敗を捕まえない | `except` を `(OSError, ValueError, http.client.HTTPException)` に広げた（sbc-njz） |
