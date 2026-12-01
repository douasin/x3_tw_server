# X3 書庫 server

給 [CrossPoint X3 繁中版](https://github.com/douasin/crosspoint_x3_tw) 用的書庫 server。在自己的電腦上執行一個指令就能用，不用部署。

X3 上的「書庫更新器」連到它之後，一鍵同步：書、閱讀位置、桌布與桌布的配置、閱讀時間、發票載具條碼。

![書分頁：拖入匯入、等確認的檔、書架](docs/screenshots/books.png)

## 它做什麼

- **匯入書**：把 `.epub` 或 `.txt` 拖進頁面。TXT 會自動判斷編碼、切章、做成 EPUB。
- **桌布**：上傳任何圖片，自動轉成 X3 的格式；在頁面上排時段、設固定圖、預覽疊在書頁上的樣子。
- **閱讀時間**：X3 交來翻頁記錄，這裡算成每天、每個時段、每本書各讀了多久，再交回 X3 顯示成熱度圖。
- **線上閱讀**：同一批書也能在手機或電腦的瀏覽器上讀，和 X3 的閱讀位置互通。可以建立用戶，各有自己的連結與進度，
  也可以設每天的閱讀時間上限；指定的日子可以把書存在手機上離線讀（飛機日）。
- **發票載具條碼**：在這裡設定，同步到 X3，結帳時在 X3 上按一下就顯示條碼。

## 開始用

需要 Python 3.12 以上。

```bash
git clone https://github.com/douasin/x3_tw_server
cd x3_tw_server
pip install django pillow
python run.py
```

啟動後會印出兩樣東西：

```
管理頁（這台電腦）      http://127.0.0.1:8080/admin/
管理頁（同一個網路裡）  http://192.168.x.x:8080/admin/

閱讀器的設定：把下面這一行存成 library_sync.json，放到 SD 卡的根目錄。
{"url": "http://192.168.x.x:8080/device/"}
```

1. 用瀏覽器打開管理頁。
2. 照它印的那一行，存成 `library_sync.json` 放到 X3 的 SD 卡根目錄。
3. 在 X3 上進「檔案傳輸 → 書庫更新器」，選 Wi-Fi，按開始。

X3 和這台電腦要在同一個 Wi-Fi。Windows 第一次執行會問要不要讓 Python 通過防火牆，要選允許，不然 X3 連不進來。

資料都存在這個資料夾裡（`data`、`shelf`、`covers`、`wallpapers`）。備份就是把這幾個資料夾複製走。

## 匯入書

把檔案拖到「匯入書」的框裡，可以一次好幾個。每個檔會先列出來：書名、作者、切成幾章、前幾個章名。看一眼沒問題，
按「放進書架」才真的進書架。

- 拖到框裡：每個檔是一本新書。
- 拖到下面某一本書上：加成那本書的一冊。
- **書名在放進書架之前定好**。X3 上顯示的書名就是它，進了書架之後不能改；要改只能刪掉重新匯入，閱讀位置會重來。

### TXT 怎麼切章

一行不超過 40 個字、不是以句號或逗號結尾，而且開頭是下面任何一種，就當成章名：

```
第 N 章／節／回／卷／部／集／篇／話      N 是國字或數字
序章、序幕、楔子、引子、前言、終章、尾聲、後記、番外
卷 N
Chapter N、Prologue、Epilogue
```

- 找不到兩個以上的章名時，改成每 8,000 字切一份。
- 一章超過 30,000 字時再切成（1）（2）。太長的一章在 X3 上排版很慢。
- 編碼依序試 UTF-8、UTF-16、Big5、GB18030。確認畫面上的章名是亂碼，就是編碼判錯了，請先把檔案轉成 UTF-8 再匯入。
- 不做簡繁轉換。

這幾個數字寫在 `novellib/txt_book.py` 的開頭，可以改。

## 桌布

![桌布分頁](docs/screenshots/wallpapers.png)

上傳的圖會轉成 528×792、四階灰，X3 直接顯示不用再轉。可以選裁切填滿或完整顯示，以及要不要用網點模擬深淺。

配置區可以設：休眠時顯示什麼、六個時段各自的星期與時間、固定顯示哪一張、時段和固定圖誰優先、疊在書頁上時哪幾種
深淺要透明。「現在休眠會顯示」那一行會告訴你照目前的配置 X3 現在會挑哪一張。

X3 上也能改同一份配置。兩邊都改過時，以比較晚改的那邊為準。

## 線上閱讀與用戶

![閱讀分頁](docs/screenshots/reading.png)

「我的書架」是你自己的線上閱讀器，和 X3 共用閱讀位置。建立用戶之後，每位用戶有自己的連結、自己的閱讀進度，
可以個別設定看得到哪些書、每天能讀多久。

<img src="docs/screenshots/reader_shelf_phone.png" width="260" alt="手機上的書架"> <img src="docs/screenshots/reader_page_phone.png" width="260" alt="手機上的閱讀頁">

## 設定

![設定分頁](docs/screenshots/settings.png)

- **發票載具條碼**：填你的手機條碼（`/` 開頭加 7 個字），同步後 X3 的電源鍵短按可以設成顯示它。
- **裝置**：連過來的每一台 X3 與它最後同步的時間。
- **字型補充檔**：見下面。

## 手機上用

<img src="docs/screenshots/books_phone.png" width="260" alt="手機上的書分頁">

管理頁在手機上是另一種排法，功能相同。

## 放到公網

預設值是給「只在自己家裡的網路用」的：路徑是固定的 `/admin/` 與 `/device/`，寫入不用密碼。**照這樣直接對外開放，
任何人都能進你的管理頁刪書。** 要讓外面連得到，三件事都要做：

### 1 把路徑換成猜不到的字串，並設 PIN

在這個資料夾建一個 `.env` 檔：

```
DASH_PATH=換成一長串猜不到的字
DEVICE_PATH=換成另一長串猜不到的字
DASH_PIN=你的PIN
DASH_PORT=8080
```

兩個路徑各用一串亂數，例如執行兩次 `python -c "import secrets; print(secrets.token_urlsafe(24))"`。兩個不可以相同。

- 管理頁變成 `https://你的網域/<DASH_PATH>/`，知道這個網址才打得開。
- 每一個寫入（匯入、刪除、改設定）還要再輸入 PIN。
- X3 的 `library_sync.json` 裡的網址改成 `https://你的網域/<DEVICE_PATH>/`。

### 2 前面放一層 https

這支程式自己只會講沒有加密的 http。直接把它的埠開到公網，PIN 與書的內容都是明碼在網路上傳。

在它前面放一個會處理 https 的服務，把收到的請求轉給 `http://127.0.0.1:8080`。常見的做法：

- 有自己的網域與主機：用 Caddy 或 Nginx 當反向代理。Caddy 的設定只有兩行：

  ```
  你的網域 {
      reverse_proxy 127.0.0.1:8080
  }
  ```

- 沒有固定的對外位址：用通道服務（例如 Cloudflare Tunnel），它會給你一個 https 的網址並轉到這台電腦。

不要在路由器上把 8080 直接對外轉送。

### 3 X3 可以同時設兩個位址

在家裡走區域網路比較快，出門才走公網：

```json
{
  "url": "https://你的網域/<DEVICE_PATH>/",
  "directUrl": "http://192.168.x.x:8080/<DEVICE_PATH>/"
}
```

X3 會先試 `directUrl`，連不上才用 `url`。

### 要知道的事

- 用戶的閱讀連結（`/u/…`）本身就是通行證，拿到連結的人就能讀那位用戶看得到的書。不要貼在公開的地方；外流了就在管理頁按
  「換一段新的連結」。
- 路徑與 PIN 是唯一的保護，沒有帳號系統，也沒有登入失敗的次數限制。PIN 請不要用太短的。
- 你放上去的書要自己確認有權利這樣放。

## 字型補充檔

X3 的閱讀字型為了省空間只收常用字，書裡出現字型沒有的字會顯示成方框。這個 server 可以在每次匯入書之後自動找出
缺的字，做成補充字型檔，同步時交給 X3。

這個功能要有字型的原始檔才會啟用，目前還沒有整理成「下載就能用」的樣子（見 [TODO.md](TODO.md)）。沒有啟用時不影響
其它功能；[CrossPoint X3 繁中版的 Releases](https://github.com/douasin/crosspoint_x3_tw/releases) 裡的字型壓縮檔已經附了
一份現成的補充檔。

## 給想自己接的人

X3 和 server 之間是純文字、一行一筆的介面，定義寫在韌體倉的
[`src/sync/LibrarySync.h`](https://github.com/douasin/crosspoint_x3_tw/blob/main/src/sync/LibrarySync.h) 開頭，
這邊的實作在 `admin/device_views.py`。管理頁的路由列在 `admin/server.py` 開頭。

## 授權

MIT，見 [LICENSE](LICENSE)。`novellib/cpfont_tools/` 裡的字型轉檔程式來自 CrossPoint Reader，授權見那個資料夾裡的 LICENSE。
