# VRM MCP Proxy - Change Notes

## 2026-12-29 GitHub 配布版の更新

- 通常版と軽量版に共通の `_vrmah_routing.py` を追加しました。更新時は起動スクリプトと同じディレクトリに置いてください。既存の設定ファイルはそのまま使えます。
- 配布版の `config.json` と `config_for_codex.json` では追加配信と音声の並列送信を無効にしています。PC が使えないときだけ他の端末でも再生するには、[README の設定例](README.md#fanout)を参照してください。
- 配信の動作を実機なしで確認する `test_vrmah_fanout.py` を同梱しました。

## 2026-12-28 音声の並列送信

- 通常版と軽量版で `vrmah.parallel_waveplay` を追加しました。有効にすると、候補の事前確認に成功した時点で、その端末と追加先に同じ WAV を並列送信します。
- 並列送信後に主端末の応答が失われたときは、二重再生を避けるため再送しません。通常版でも音声合成と再生要求のエラーを区別します。
- 各 VRMAH 本体は変更していません。端末間の時計のずれを補正して再生開始時刻を指定する方式は次期バージョンの検討事項です。

## 2026-12-28 フォールバック成功時の追加配信

- 通常版・軽量版の両方で、成功した候補ごとに `vrmah.fanout` の `cast` へ VRM コマンドや合成済み音声を送れるようにしました。`broadband` も使用できます。
- `fallback_ttl_sec` で元の優先順に戻すまでの秒数を、`connect_timeout_sec` で接続待ちの上限を設定できます。
- 既存の環境を更新する際は、両スクリプトと共通の `_vrmah_routing.py` を同じディレクトリに置いてください。

## 2026-12-27 英語版の廃止

- 英語版を廃止し、GitHub の英語版リポジトリを非公開にしました。今後は日本語版のみを更新します。

## 2026-10-28: Claude Desktop と Claude Code の host_kind を分離

- `_lifecycle._detect_host_kind()` が、Claude Desktop 本体（`WindowsApps\Claude_*` / `AnthropicClaude` / `Claude.app`）を親に持つインスタンスを `claude-desktop` と判定するように変更。Claude Code CLI（パスに `claude-code` を含む）配下は従来どおり `claude`
- 背景: どちらも `host_kind=claude` で identity が一致していたため、Claude Code セッションの起動時に supersede（デフォルト有効）が Desktop chat / Cowork 側のインスタンスを停止し、Desktop で「実行を停止しました」になっていた
- 設定変更は不要。Desktop 側は引き続き `--supersede-older 0` を指定する

## 2026-06-12: lifecycle 制御の CLI オプション追加 (Claude Desktop / Cowork 対応)

- `--supersede-older {0,1}` / `--parent-watch-sec SEC` を追加 (`VRMAH_SUPERSEDE_OLDER` / `VRMAH_PARENT_WATCH_SEC` を上書き。優先順位: CLI > env > デフォルト)
- 背景: Claude Desktop は chat ウィンドウと Cowork セッションがそれぞれ別インスタンスを起動するのが正常動作。supersede 有効のままだと新インスタンスが旧を停止し、停止された接続側で "Server disconnected" が頻発していた
- Claude Desktop の `claude_desktop_config.json` では `--supersede-older 0` を指定すること。Claude Code CLI / Codex / VSCode はデフォルトのまま (config 変更不要)
- ゾンビ掃除は stdin EOF / parent watchdog で引き続き機能 (Claude は切断時に stdin を正しく閉じることを lifecycle_events.jsonl で確認済み)
- README.md に「プロセスライフサイクル管理」セクションを追加

## 2026-06-06: MCP lifecycle 対策追加

- `_lifecycle.py` を追加し、stdio MCP プロセスの lifecycle 管理を導入
- 起動時に `instance_registry.json` へ実行中インスタンスを登録し、同一 identity の古い世代を supersede するように変更
- hard idle timeout は既定で無効化し、Codex Desktop が保持している現行 transport を時間経過だけで閉じないように変更
- parent watch / native parent wait により、親プロセス終了時の自動終了を補助
- `vrmah_mcp_proxy.py` は request in-flight を `_lifecycle.mark_request_start/end()` で計測し、処理中に watchdog が終了しないように変更
- `vrmah_minimum_proxy.py` にも同じ `_lifecycle.py` ベースの lifecycle 管理を追加
- registry identity に `script_file` を追加し、`vrmah_mcp_proxy.py` と `vrmah_minimum_proxy.py` が同一 config/base_url でも互いに supersede しないように変更
- `.gitignore` に lifecycle runtime files (`instance_registry.json`, `instance_registry.json.lock`) の除外を追加

## 2026-04-04: VRMAH本体バージョンv2.3.0 対応

## 2026-04-04: FK ヘルパーツール追加 + クライアントサイド bones フィルタ

### 新規 MCP ツール (3種)

- `fk_sample_pose`: アニメーション中に N 回 `fk get_all` をサンプリングし、各ボーン・各軸の min/max/avg 統計を返す
  - signed angle 正規化 (-180..180) + unwrap による連続角展開で統計精度を確保
- `fk_snapshot_to_frame`: 現在の FK ボーン回転を `ik animation op=edit` で IK アニメーションフレームとして保存 (rotation のみ)
- `fk_rotate_delta`: 指定ボーンの現在回転に delta を加算して `fk set` (coord=global 対応)

### 新規ユーティリティ (内部)

- `_signed_angle()`: 0-360 Euler を -180..180 に正規化
- `_extract_error_message()`: VRMCommandResult からエラーメッセージを抽出 (フォールバック付き)
- `_unwrap_angles()`: signed 角度の時系列を連続角に展開 (隣接差 < 180 前提)
- `_fk_get_all()`: `fk get_all` の薄いラッパー (`main` キーワードのみサーバーに渡す)
- `_filter_bone_list()`: カンマ区切りボーン名によるクライアントサイドフィルタ

### bones パラメータ拡張 (fk_sample_pose, fk_snapshot_to_frame)

- `"main"`: VRM Agent Host 側で主要18ボーンに絞り込み (従来通り)
- カンマ区切りボーン名 (例: `"Hips,Spine,Head"`): サーバーから全ボーン取得後、MCP Proxy でクライアントサイドフィルタ (新規)
- 省略: 全ボーン (従来通り)

### ツール定義 (schema)

- 3 ツールを `_tool_definitions()` に追加
- `_handle_tool_call()` にディスパッチ分岐追加
- bones パラメータの description を更新: カンマ区切り対応を明記

### ドキュメント更新

- `instructions.md`: FK セクションに MCP Proxy ヘルパーツール概要を追加
- `detailed_instructions.md`: MCP Proxy FK ヘルパーツールセクション新設、get_all bones パラメータにクライアントサイドフィルタの説明追加
