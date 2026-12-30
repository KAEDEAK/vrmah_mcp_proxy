# VRM MCP Proxy

Claude Code、Codex、VS Code などの MCP クライアントから VRM Agent Host のアバターを操作し、VOICEVOX で合成した音声を再生できます。

通常は指定した1台の PC に送信します。接続できないときは別の PC に切り替えます。`vrmah.fanout` を設定すると、切り替え先に応じて、ほかの PC にも同じコマンドや音声を送れます。

[初めて使う方へ](for_human.md) · [セットアップ](#セットアップ) · [fanout（複数の PC を使う例）](#fanout) · [変更履歴](change_notes.md)

**以前のバージョンから更新する場合**は、使用中の設定ファイルを保存し、通常版・軽量版ともに新しい `_vrmah_routing.py` を起動スクリプトと同じディレクトリに置いてください。配信機能を使わない場合もこのファイルが必要です。既存の設定はそのまま使えます。更新後は MCP サーバーを再起動してください。

![Screenshot](./image/vrmah_mcp_vscode.png)


## 接続と設定方法の解説・用語 (このセクションは人間・入門者向け)
### MCPの設定
VSCodeの場合: .mcp.json に追加

#### 基本（1つの config で使う場合）
```json
{
  "mcpServers": {
    "vrm_proxy": {
      "command": "python",
      "args": [
        "C:/path/to/VRMAgentHost/vrmah_mcp_proxy/vrmah_mcp_proxy.py"
      ]
    }
  }
}
```
デフォルトで `config.json` が読み込まれます。

#### エージェントごとに config を分ける場合
`--config` オプションで別の設定ファイルを指定できます。
接続先サーバーや音声を分けたい場合に便利です。
```json
{
  "mcpServers": {
    "vrm_proxy_for_claude": {
      "command": "python",
      "args": [
        "C:/path/to/VRMAgentHost/vrmah_mcp_proxy/vrmah_mcp_proxy.py"
      ]
    },
    "vrm_proxy_for_codex": {
      "command": "python",
      "args": [
        "C:/path/to/VRMAgentHost/vrmah_mcp_proxy/vrmah_mcp_proxy.py",
        "--config", "config_for_codex.json"
      ]
    }
  }
}
```
- サーバー名が異なるため、ツール名のプレフィックスも変わります
  - Claude: `mcp__vrm_proxy_for_claude__voicevox_speak` など
  - Codex: `mcp__vrm_proxy_for_codex__voicevox_speak` など
- config ファイルは `vrmah_mcp_proxy/` ディレクトリに配置してください
- CLAUDE.md / CODEX.md 等の ToolSearch クエリも対応するプレフィックスに合わせてください

###  接続イメージ
```
VSCode, LLM CLI などの環境 <--> vrmah_mcp_proxy <--> 各サーバー(vrmah,voicevox)
```
お使いのコンピュータ上で実行するなら `http://localhost:<port>/` とします。
別のコンピュータでサーバーを実行しているならそのコンピュータの IPアドレスです。
Windows 11 + WSL などの場合、localhost では接続できない場合があります。

その場合は、そのコンピュータのIPアドレスを指定してください。
困ったらお使いのLLMにこのドキュメントを読むよう指示してください。


このドキュメントは基本的に AI用 です。
自分の環境を踏まえて以下のように指示すれば設定してくれます。
例:
```
環境は Windows 11 , Powershell + Claude Code
vrmah_mcp_proxy\spec\mcp_setup_*.txt を参考に VRM Agent Host の MCPの設定をして。
```
```
環境は Windows 11 , WSL + Codex
vrmah_mcp_proxy\spec\mcp_setup_*.txt を参考に VRM Agent Host の MCPの設定をして。
```
```
環境は Windows 11 , VS Code + Claude Code
vrmah_mcp_proxy\spec\mcp_setup_*.txt を参考に VRM Agent Host の MCPの設定をして。
```
環境がわからないということはないと思うけど、環境はAI側でも把握できます。
分からなければ安全のため調べてから設定するように言ってください。

なお、claude code から claude code の MCPを設定すると
編集対象のファイルが実行中のセッションと競合すると考えられるので、エラーが出ると思いますが何とかしてくれるはずです。
完了したら CTRL+C などで終了し、claude --resume で再開してください。そして次のように言います。
```
再起動したので挨拶などのテストをしてみてください
```

### 重要
なお、自動的な VRMの操作や発声を誘発させるには、Agents.md や CLAUDE.md に
それらの利用を推奨する記載をするため、変更する必要が出てきます。
以下の内容を記載してください。

#### CLAUDE.md への追記例

```markdown
## Avatar Communication (MCP)

作業の節目で MCP ツールを使い、アバターを通じてユーザーにフィードバックを提供する。
**毎ターン発話しない** - 重要な節目のみ。

### 使用する MCP ツール

| ツール | 用途 |
|--------|------|
| `voicevox_speak` | テキスト音声合成でアバターが発話 |
| `vrm_command` | アニメーション再生・表情変更など |
| `batch_vrm_commands` | 複数コマンドの一括実行 |

### 発話タイミングと内容

| タイミング | 音声（短く） | アニメーション |
|-----------|-------------|---------------|
| 作業開始 | 「了解、やってみるね」 | Idle_energetic |
| 作業完了 | 「できたよ！」 | Idle_cute + Layer_nod_once |
| 確認必要 | 「ここ確認してほしいな」 | Idle_think + Layer_tilt_neck |
| エラー発生 | 「うーん、問題があるみたい」 | Idle_concern |
| 長時間作業中 | 「まだ作業中だよ」 | Idle_calm |

### 実行例
完了時:
  voicevox_speak: text="できたよ！確認してね"
  vrm_command: target=animation, cmd=play, params={"id": "Idle_cute", "seamless": "y"}
  vrm_command: target=animation, cmd=play, params={"id": "Layer_nod_once"}

### ルール
- 音声は1文、15文字以内を目安
- 詳細説明は通常のテキストで
- 連続作業時は最後にまとめて1回
- ユーザーが急いでいる場合は省略可
```

バックアップなどの復元可能な対策を取った上で各自の責任においてお試しください。

### 補足
- vrmah は利用前に起動し、VRMを読み込む等、セットアップ済みの状態にしておいてください。
(手っ取り早く試したい場合、ブラウザで vrmah のエンドポイントを開くと TEST 用のセットアップサンプルがあります)
- voicevox も、利用前に起動しておいてください。　音声は config.json で指定できます。

- ドキュメント中、以下の表現は、IPアドレスが入ります。例：<ip-address-voicevox-candidate> 
<ip-address-vrmah>
<ip-address-voicevox>

### 用語
- `vrmah`    ... VRM Agent Host (アバター本体。サーバープログラム)
- `voicevox` ... 音声合成エンジン（これもサーバープログラム）


## プロセスライフサイクル管理

vrmah_mcp_proxy は MCP host 起因のプロセス蓄積（ゾンビ化）を防ぐため、`_lifecycle.py` による watchdog を内蔵しています:

- **stdin EOF** — host が stdin を閉じたら自動終了（正常な切断経路）
- **parent watchdog** — 親プロセス消失を検出して自動終了
- **supersede** — 同一構成の古いインスタンスを startup 時に停止（デフォルト有効）

### ホストによる使い分け（重要）

| ホスト | supersede | 理由 |
|--------|-----------|------|
| Claude Code CLI / Codex CLI / VSCode 拡張 | 有効（デフォルトのまま） | host 側の管理が不完全な場合に旧プロセスが残るため、掃除が必要 |
| Claude Desktop / Cowork | **無効（`--supersede-older 0`）** | chat と Cowork セッションがそれぞれ別インスタンスを起動するのが正常動作。supersede 有効だと新インスタンスが旧を kill し、kill された接続側で "Server disconnected" が頻発する |

Claude Desktop 本体（Electron）から起動されたインスタンスは `host_kind=claude-desktop`、デスクトップアプリ内の Claude Code セッション（`...\Claude\claude-code\<ver>\claude.exe` 配下）は `host_kind=claude` として別 identity になります。そのため Claude Code 側の supersede が Desktop 側のインスタンスを停止することはありません。

### CLI オプション（env 変数より優先）

| オプション | 対応 env（デフォルト） | 説明 |
|-----------|----------------------|------|
| `--supersede-older {0,1}` | `VRMAH_SUPERSEDE_OLDER` (1) | 古い世代の自動停止を制御 |
| `--parent-watch-sec SEC` | `VRMAH_PARENT_WATCH_SEC` (30) | 親プロセス監視の polling 周期秒数。0 で無効 |

無指定なら env → デフォルトの順で従来通り動作するため、既存ホストの設定変更は不要です。

Claude Desktop（`claude_desktop_config.json`、設定 → デベロッパー → 構成を編集）の設定例:

```json
{
  "mcpServers": {
    "vrm_proxy_for_claude_cowork": {
      "type": "stdio",
      "command": "python",
      "args": [
        "C:/path/to/vrmah_mcp_proxy/vrmah_mcp_proxy.py",
        "--supersede-older", "0"
      ]
    }
  }
}
```

### 診断

- `--lifecycle-inspect` / `--lifecycle-prune` / `--lifecycle-print-identity` — レジストリ状態を JSON で出力して終了
- `lifecycle_events.jsonl` — startup / shutdown / supersede_terminate / stdin_eof などのイベント履歴
- その他の env（`VRMAH_PROC_HARD_IDLE_SEC`, `VRMAH_NATIVE_PARENT_WAIT`, `VRMAH_SUPERSEDE_GRACE_SEC`, `VRMAH_LIFECYCLE_LOG`, `VRMAH_STDIN_EOF_GRACE_SEC`）は `_lifecycle.py` 冒頭のコメント参照

## 機能

| ツール | 説明 |
|--------|------|
| `vrm_command` | VRM Agent Host への HTTP コマンド送信 |
| `batch_vrm_commands` | 複数コマンドの順次実行 |
| `voicevox_speak` | テキスト音声合成 + VRM Agent Host で再生 |
| `voicevox_speakers` | 利用可能なスピーカー一覧取得 |

通常版と軽量版のどちらでも、[フォールバック時の追加配信（`vrmah.fanout`）](#fanout)を設定できます。ツールを呼び出すのは1回だけです。

## 必要環境

- Python 3.x (`python`, `python3`, `py` のいずれかが PATH に通っていること)
- `requests` ライブラリ (`pip install requests`)
- VRM Agent Host (稼働中)
- VOICEVOX (音声合成を使用する場合)

## セットアップ

### 1. config.json の設定

通常は `config.json`、起動時に `--config` を指定した場合はそのファイルを編集します。追加配信と音声の並列送信は、設定を省略すると無効です。

**PC 1台で使う場合**は `vrmah.host` を設定し、`candidates` と `fanout` を空の配列にします。プロキシと同じ PC で VRM Agent Host を起動する場合の最小構成です。音声を使う場合は配布ファイルの `voice` も残し、`voice.server` を設定してください。

```json
{
  "vrmah": {
    "host": "http://localhost:34560",
    "candidates": [],
    "fanout": []
  }
}
```

<a id="fanout"></a>

#### フォールバック成功時の追加配信（`vrmah.fanout`）

`vrmah` 内の `candidates` の下に、任意で `fanout` を追加できます。`candidates` には順に試す候補を、`fanout` には候補ごとの追加配信ルールを指定します。通常は、送信に成功した候補の URL が `target` と一致すると、そのルールの `cast` にも送信します。

##### 複数の PC を使う例

PC A を通常の送信先にし、PC A に接続できないときは PC B、PC C の順に試します。ここでは **PC B が受け付けたときだけ、PC C にも送る** ように設定します。

次の例の `pc-a.example`、`pc-b.example`、`pc-c.example` は説明用のホスト名です。各 PC で VRM Agent Host を起動し、ホスト名とポート番号を実際の接続先に置き換えてください。既存の設定に追加する場合は、`vrmah` 内の項目だけを編集します。

```json
{
  "vrmah": {
    "host": "http://pc-a.example:34560",
    "candidates": [
      "http://pc-b.example:34560",
      "http://pc-c.example:34560"
    ],
    "fanout": [
      {
        "target": "http://pc-b.example:34560",
        "cast": ["http://pc-c.example:34560"]
      }
    ]
  }
}
```

| 初回の送信結果 | 受信する PC |
|---|---|
| PC A が受け付けた | A のみ |
| PC A に接続できず、PC B が受け付けた | B と、追加送信に成功した場合は C |
| PC A と PC B に接続できず、PC C が受け付けた | C のみ |

PC C は `candidates` と `cast` の両方にあります。PC B が成功した時点で候補の試行は終わるので、PC C への追加送信は1回だけです。PC C への送信に失敗しても、PC B の結果は変わりません。

##### 送信先の決まり方

- `target` には `vrmah.candidates` にある URL を指定します。先頭に昇格した候補にも同じルールが効きます。ルールのない候補では追加配信しません。
- `cast` に受信先の URL を並べます。追加先のルールは実行しません。自身と重複する URL は除外し、同じ `target` のルールが複数あれば先頭を使います。`cast` にだけ書いた端末はフォールバック候補になりません。
- 通常は主送信で HTTP 2xx が返り、JSON に `succeeded: false` や `ok: false` がない場合に配信します。音声の並列送信だけは次節の手順で送ります。`always_success` による見かけ上の成功では送りません。次の候補を試すのは従来どおり接続エラーとタイムアウト時です。
- 通常版と軽量版の VRM コマンドと音声再生が対象です。状態取得や設定変更も同じ宛先へ送るため、信頼できる端末を指定してください。`absolute_url` で指定した直接送信、VOICEVOX の合成処理、`soma_to_vrm` へのリクエストは対象外です。音声は一度だけ合成し、同じ WAV を配ります。
- 端末ごとに並行して送信し、同じ端末内では順番を保ちます。主送信の結果は追加先の応答を待たずに返します。追加先は接続1秒・読み取り3秒でタイムアウトし、失敗時や端末ごとの上限（処理中を含む8件）に達した場合は警告を記録します。再送はしません。
- `fanout` の別名として `broadband` も使用できます。両方ある場合は `fanout` が優先されます。追加配信を止めるには `"fanout": []` と指定するか、両方のキーを省略します。

`voice.server` と `voice.candidates` は音声を合成する VOICEVOX の接続先です。再生する端末の URL は `vrmah` 側に設定してください。話者は `voice.style_id` で指定し、通常版の `voicevox_speakers` で ID を確認できます。

`vrmah.always_success` と `voice.always_success` は、それぞれ再生先と合成先の全候補に接続できない場合に成功扱いで返す設定です。接続確認中は `false` を推奨します。

#### 音声のずれを小さくする

`vrmah.parallel_waveplay` を `true` にすると、通常版と軽量版の `voicevox_speak` で、主端末と追加先へ同じ WAV を並列に送ります。PC 単独の再生、追加先のない候補、アニメーションなどの通常コマンドには影響しません。省略時と `false` の場合は、主端末が再生要求を受け付けてから追加先に送ります。

1. 追加先のある候補にだけ `GET /waveplay/` で再生状態を問い合わせます。接続できなければ次の候補を試します。この確認は接続最大1秒、応答最大3秒で、より短いタイムアウト設定も適用します。
2. 確認に成功したら、その候補と追加先に `POST /waveplay/` を並列に送ります。上の例でこの設定を有効にすると、PC B の事前確認が成功した時点で PC B と PC C に同じ WAV を送ります。今回すでに試した候補は追加先から除きます。GET 未対応などで確認が拒否された場合は、主端末への POST 成功後に追加先へ送ります。
3. 並列送信後は、主端末が拒否しても追加先では再生される場合があります。主端末の応答が途切れた場合は、二重再生を防ぐため別の候補に再送せず、エラーを返します。

事前確認の往復時間がかかる代わりに、主端末の WAV 受信や再生処理が終わるまで他の端末を待たせずに済みます。各端末は受信後に再生するため、通信、端末内の待ち行列、スピーカー出力の差は残ります。

#### 元の優先順に戻すタイミング

`vrmah.fallback_ttl_sec` は成功した候補を先頭で使う秒数です。指定した時間を過ぎると、次の送信で `host` から元の順に試します。上の例では PC A を最初に試します。送信のたびに期限が延びることはありません。省略すると次の接続失敗まで選択した候補を優先します。

`vrmah.connect_timeout_sec` は各 PC への接続待ちの上限秒数です。接続後の応答待ちには各コマンドのタイムアウトが使われます。両設定とも正の数で指定します。

設定はプロキシの起動時に読み込みます。変更後は MCP サーバーを再起動してください。

### 2. 環境別セットアップ

利用環境に応じたセットアップ手順を参照してください:

| 環境 | セットアップ手順 | 設定ファイル |
|------|-----------------|-------------|
| VSCode 拡張 | [spec/mcp_setup_for_vscode.txt](spec/mcp_setup_for_vscode.txt) | `.mcp.json` |
| VSCode グローバル | [spec/mcp_setup_for_vscode_global.txt](spec/mcp_setup_for_vscode_global.txt) | `~/.claude.json` / `~/.codex/config.toml` |
| Claude Code CLI | [spec/mcp_setup_for_claude.txt](spec/mcp_setup_for_claude.txt) | `~/.claude.json` |
| Codex CLI | [spec/mcp_setup_for_codex.txt](spec/mcp_setup_for_codex.txt) | `~/.codex/config.toml` |

### 3. VRM Agent Host の初期化（必要な場合のみ）

VRM Agent Host が既に起動中でセットアップ済み（VRM ロード済み）であれば、このステップは不要です。
VRM が読み込まれていない場合や、ユーザーから初期化を指示された場合に、以下のスクリプトを実行してください:

- Windows (cmd): `setup/setup_example.bat`
- Windows (PowerShell): `setup/setup_example.ps1`
- Linux / WSL: `setup/setup_example.sh`

スクリプト内の `SERVER` 変数を自分の環境に合わせて変更してください。

### 4. 接続確認

セッションを再起動後、通常版では `vrm_command` の `target=animation`、`cmd=getstatus` で音を出さずに確認できます。軽量版では `vrm_animation` を使います。VOICEVOX の設定が有効な場合はどちらも `voicevox_speak` を利用できます。

複数の PC を使う例では、まず PC A だけが反応することを確認します。次に PC A の VRM Agent Host を停止して同じ操作を行い、PC B と PC C の動作を確認します。PC A の VRM Agent Host を再開した後は、`fallback_ttl_sec` の経過後にもう一度送信してください。期限を設定していない場合は MCP サーバーの再起動で最初の優先順に戻せます。

### 実機を使わずにテストする

リポジトリのルートで次のコマンドを実行します。通常版・軽量版を一時設定とローカルの模擬サーバーで動かし、送信先の選択、重複防止、音声の並列送信、PC への復帰を検証します。実機や VOICEVOX の起動は不要です。

```shell
python -B -m unittest -v test_vrmah_fanout
```

## フレーミング対応

本サーバーは以下の2つのフレーミング方式に対応しています:
- **Content-Length フレーミング** (LSP 方式): VSCode 拡張が使用
- **NDJSON フレーミング** (改行区切り JSON): CLI ツールが使用

初回メッセージから自動検出するため、利用者側の特別な設定は不要です。

## 使用例

### アニメーション再生

```
vrm_command: target=animation, cmd=play, params={"id": "Idle_cute", "seamless": "y"}
```

### 音声合成

```
voicevox_speak: text="こんにちは"
```

### 組み合わせ（アバターコミュニケーション）

```
voicevox_speak + animation で発話しながらアニメーション
```

## トラブルシューティング

### MCP サーバーが接続できない

1. **Python パスの確認**: `python --version` が動作するか確認
2. **requests の確認**: `python -c "import requests"` がエラーにならないか確認
3. **VRM Agent Host の稼働確認**: ブラウザまたは curl で `http://<ホスト>:34560/?target=vrm&cmd=getLoc` に応答があるか確認

### ツールが表示されない

セッションを完全に再起動してください。既存セッションでは新規登録した MCP サーバーを認識しないことがあります。

## ファイル構成

```
vrmah_mcp_proxy/
├── vrmah_mcp_proxy.py         # 通常版
├── vrmah_minimum_proxy.py     # 軽量版
├── _vrmah_routing.py          # 両方に必須。送信先の選択と追加配信
├── _lifecycle.py              # プロセスの終了と世代の管理
├── test_vrmah_fanout.py       # 実機不要の配信テスト
├── config.json                # 接続設定（デフォルト）
├── config_for_codex.json      # Codex 用接続設定（--config で指定）
├── README.md                  # このファイル
├── change_notes.md            # 変更履歴
├── for_human.md               # 初めて使う方向けの手順
├── minimum_instructions.md    # 軽量版ツールの使い方
├── instructions.md            # API クイックリファレンス
├── detailed_instructions.md   # API 詳細リファレンス
├── animation_ids.txt          # アニメーション ID 一覧
├── voicevox_speaker_list.json # VOICEVOX スピーカー一覧
├── setup/
│   ├── setup_example.bat      # VRM Agent Host 初期化スクリプト (cmd)
│   ├── setup_example.ps1      # VRM Agent Host 初期化スクリプト (PowerShell)
│   └── setup_example.sh       # VRM Agent Host 初期化スクリプト (bash)
└── spec/
    ├── mcp_setup_for_claude.txt        # Claude Code CLI 用セットアップ
    ├── mcp_setup_for_codex.txt         # Codex CLI 用セットアップ
    ├── mcp_setup_for_vscode.txt        # VSCode 拡張用セットアップ（プロジェクト単位）
    └── mcp_setup_for_vscode_global.txt # VSCode グローバル環境用セットアップ
```

## 英語版について

英語版は廃止しました。今後は日本語版のみを更新します。

The English version has been discontinued. Future updates will be available in Japanese only.
