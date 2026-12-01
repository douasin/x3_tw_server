# cpfont_tools

閱讀器裝置的 SD 卡字型（`.cpfont`）轉檔程式，從閱讀器韌體的原始碼原樣複製過來，沒有改動：

| 檔案 | 來源（韌體原始碼裡的位置） |
|---|---|
| `fontconvert_sdcard.py` | `lib/EpdFont/scripts/fontconvert_sdcard.py` |
| `shaping_blob.py` | `lib/EpdFont/scripts/shaping_blob.py` |
| `cpfont_version.py` | `lib/EpdFont/scripts/cpfont_version.py` |

用途：`novellib/font_supplement.py` 用它產生字型的補充檔，格式才會和裝置讀的一致。
韌體的檔案格式版本變了（`cpfont_version.py` 的 `CPFONT_VERSION`）就要重新複製這三個檔，並重新產生補充檔。
授權照韌體原始碼的 LICENSE。

這三個檔照原本的寫法互相以最上層模組名稱匯入（`import cpfont_version`），所以是當成獨立的程式執行，
不是當成 `novellib` 的子模組匯入。
