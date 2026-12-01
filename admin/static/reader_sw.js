// 線上閱讀器的 service worker：讓書架與閱讀頁在沒有網路時開得起來，已下載的冊讀得到，
// 離線時存的閱讀位置與存的時刻先留著、連上之後補傳（時刻由伺服器算成閱讀時間）。
//
// 一律先問伺服器，問不到（沒有網路）才用留在這台裝置上的那一份；所以有網路時，
// 閱讀時間限制、書的更新都照伺服器說的。
// 章節與插圖只從「下載」留下來的那一份離線讀得到（書架頁的下載功能寫入）；平常讀過的章節不會自己留下來。
//
// 每位讀者的網址各有一個 service worker，留下來的東西名稱都帶著那個網址，同一個瀏覽器裡的不同讀者互不相通。

const SCOPE = self.registration.scope;
const SHELL_CACHE = "reader-shell:" + SCOPE;
const DATA_CACHE = "reader-data:" + SCOPE;
const QUEUE_CACHE = "reader-queue:" + SCOPE;
const VOLUME_CACHE_PREFIX = "reader-volume:" + SCOPE + ":";
const SHELF_SHELL_KEY = SCOPE + "shell/shelf";
const READING_SHELL_KEY = SCOPE + "shell/reading";
const QUEUE_KEY_PREFIX = SCOPE + "queue/";
const SIGNALS_CACHE = "reader-signals:" + SCOPE;
const SIGNALS_KEY = SCOPE + "signals";
// 離線時的一段閱讀最多記這麼多個間隔，再多就另起一段（伺服器一段最多收 4000 個）
const MAX_GAPS_IN_STRETCH = 2000;
const READING_TIME_PATH = "api/reading_time/";

// 伺服器的最後一份回應留下來、離線時拿來用的那幾種資料
const KEPT_DATA_PATTERN = /^(api\/shelf\/|api\/book\/\d+\/|api\/limit\/|cover\/\d+\/|app\.webmanifest|app_icon_\d+\.png|reading_stats\.js)$/;
const BOOK_PATTERN = /^api\/book\/\d+\/$/;
const VOLUME_CONTENT_PATTERN = /^(?:api\/chapter|image)\/(\d+)\//;
const PROGRESS_PATH = "api/progress/";

function jsonResponse(status, value) {
  return new Response(JSON.stringify(value), {status: status, headers: {"Content-Type": "application/json; charset=utf-8"}});
}

function shellKeyOf(url) {
  return url.searchParams.has("book") ? READING_SHELL_KEY : SHELF_SHELL_KEY;
}

// 先問伺服器並把成功的回應留一份在 cacheName 的 key 底下；問不到時回留著的那一份，沒有留著就照樣丟出錯誤
async function fetchAndKeepCopyOrUseKeptCopy(request, cacheName, key) {
  const cache = await caches.open(cacheName);
  try {
    const response = await fetch(request);
    if (response.ok) await cache.put(key, response.clone());
    return response;
  } catch (error) {
    const kept = await cache.match(key);
    if (kept) return kept;
    throw error;
  }
}

// 這台裝置最後存的閱讀位置，每冊一筆：{body, savedAt, sent}。sent 為 false 的是離線時存的、還沒送到伺服器。
// 送到的也留著：離線開書時，留著的那份書本資料裡的「讀到哪」可能比它舊
async function rememberPosition(body, sent) {
  const cache = await caches.open(QUEUE_CACHE);
  await cache.put(QUEUE_KEY_PREFIX + body.volumeId, jsonResponse(200, {body: body, savedAt: Date.now(), sent: sent}));
}

async function rememberedPositions() {
  const cache = await caches.open(QUEUE_CACHE);
  const positions = [];
  for (const request of await cache.keys()) {
    const response = await cache.match(request);
    positions.push({key: request.url, ...(await response.json())});
  }
  return positions.sort((a, b) => a.savedAt - b.savedAt);
}

// 把還沒送出的閱讀位置照存下來的先後送給伺服器，送到的記成已送出；遇到送不出去的就停
async function sendQueuedPositionsAndMarkSent() {
  const cache = await caches.open(QUEUE_CACHE);
  for (const position of (await rememberedPositions()).filter(remembered => !remembered.sent)) {
    let response;
    try {
      response = await fetch(SCOPE + PROGRESS_PATH, {method: "POST", headers: {"Content-Type": "application/json"},
                                                     body: JSON.stringify(position.body)});
    } catch (error) {
      return;
    }
    // 伺服器不收的（例如那一冊已經不在了）留著也送不出去，拿掉
    if (response.ok) await cache.put(position.key, jsonResponse(200, {body: position.body, savedAt: position.savedAt, sent: true}));
    else if (response.status === 400 || response.status === 404) await cache.delete(position.key);
  }
}

// 離線時每次存閱讀位置的時刻，一段一段記著：[{volumeId, start, lastSignal, gaps}]，時間是 Unix 秒數，
// gaps 是每次存位置和前一次隔幾秒。連上網之後交給伺服器，由它照自己的規則算成閱讀時間；這裡不判斷算不算在讀。
async function offlineStretches() {
  const kept = await (await caches.open(SIGNALS_CACHE)).match(SIGNALS_KEY);
  return kept ? await kept.json() : [];
}

// 離線時存了一次 volumeId 這一冊的閱讀位置：接在同一冊的上一段後面，換了冊或上一段太長就另起一段
async function noteOfflineSignal(volumeId) {
  const stretches = await offlineStretches();
  const now = Math.floor(Date.now() / 1000);
  const last = stretches[stretches.length - 1];
  if (last && last.volumeId === volumeId && last.gaps.length < MAX_GAPS_IN_STRETCH) {
    last.gaps.push(Math.max(0, now - last.lastSignal));
    last.lastSignal = now;
  } else {
    stretches.push({volumeId: volumeId, start: now, lastSignal: now, gaps: []});
  }
  await (await caches.open(SIGNALS_CACHE)).put(SIGNALS_KEY, jsonResponse(200, stretches));
}

// 把離線時記下的那幾段交給伺服器，交到了就拿掉；送不出去就留著
async function sendOfflineStretchesAndRemoveSent() {
  const stretches = await offlineStretches();
  if (!stretches.length) return;
  let response;
  try {
    response = await fetch(SCOPE + READING_TIME_PATH, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({stretches: stretches.map(({volumeId, start, gaps}) => ({volumeId, start, gaps}))})});
  } catch (error) {
    return;
  }
  // 伺服器說格式不對的，留著也交不出去，一樣拿掉
  if (response.ok || response.status === 400) await (await caches.open(SIGNALS_CACHE)).delete(SIGNALS_KEY);
}

// 把離線時留下、還沒交給伺服器的東西都交出去：閱讀位置與閱讀的時刻
async function sendQueuedPositionsAndOfflineStretches() {
  await sendQueuedPositionsAndMarkSent();
  await sendOfflineStretchesAndRemoveSent();
}

// 存閱讀位置：先把離線時留下的補送，再送這一筆並記下它；
// 沒有網路時把這一筆記成還沒送出、記下這一刻，並回報已留下
async function sendPositionAndRememberItOrQueueItAndNoteOfflineSignal(request) {
  const body = await request.clone().json();
  await sendQueuedPositionsAndOfflineStretches();
  try {
    const response = await fetch(request);
    if (response.ok) await rememberPosition(body, true);
    return response;
  } catch (error) {
    await rememberPosition(body, false);
    await noteOfflineSignal(body.volumeId);
    return jsonResponse(200, {queued: true});
  }
}

// 一本書的資料。離線時用留著的那一份；這台裝置在留下那一份之後又存過閱讀位置的話，「讀到哪」換成最後存的那個
// （留下那一份之前存的不算：那一份是伺服器當時說的，可能已經包含別台裝置讀得更後面的位置）
async function bookFromServerOrKeptCopyWithRememberedPosition(request) {
  const cache = await caches.open(DATA_CACHE);
  const keptAtKey = request.url + "kept-at";
  let response;
  try {
    response = await fetch(request);
    if (response.ok) {
      await cache.put(request.url, response.clone());
      await cache.put(keptAtKey, jsonResponse(200, {keptAt: Date.now()}));
    }
    return response;
  } catch (error) {
    response = await cache.match(request.url);
    if (!response) throw error;
  }
  const book = await response.json();
  const keptAt = (await (await cache.match(keptAtKey)).json()).keptAt;
  const volumeIds = new Set(book.volumes.map(volume => volume.id));
  const remembered = (await rememberedPositions()).filter(
    position => volumeIds.has(position.body.volumeId) && position.savedAt > keptAt);
  if (remembered.length) {
    const last = remembered[remembered.length - 1].body;
    book.position = {volumeId: last.volumeId, spine: last.spine, fraction: last.fraction, textOffset: last.textOffset,
                     reportedAt: null};
  }
  return jsonResponse(200, book);
}

// 今天能不能離線閱讀，照書架資料最後一次帶來的規則（offline：limited、flightDays、timezone）：
// 沒有閱讀時間限制的讀者隨時可以；有限制的只有飛機日可以。規則沒有留到時不行。
// 書架頁（reader_shelf.html）有同一個判斷，兩邊要一致。
async function isOfflineReadingAllowedToday() {
  const kept = await (await caches.open(DATA_CACHE)).match(SCOPE + "api/shelf/");
  if (!kept) return false;
  const rules = (await kept.json()).offline;
  if (!rules.limited) return true;
  const today = new Intl.DateTimeFormat("en-CA", {timeZone: rules.timezone, year: "numeric", month: "2-digit", day: "2-digit"})
    .format(new Date());
  return rules.flightDays.includes(today);
}

// 章節與插圖：有網路時照伺服器的；沒有網路時只有下載過的那一冊讀得到，而且今天要可以離線閱讀
async function volumeContentFromServerOrDownload(request, volumeId) {
  try {
    return await fetch(request);
  } catch (error) {
    if (!(await isOfflineReadingAllowedToday())) {
      return jsonResponse(503, {error: "沒有網路。有閱讀時間限制時，只有飛機日可以離線閱讀"});
    }
    const downloaded = await (await caches.open(VOLUME_CACHE_PREFIX + volumeId)).match(request.url);
    return downloaded || jsonResponse(503, {error: "沒有網路，這一冊沒有下載"});
  }
}

self.addEventListener("install", event => {
  // 兩個頁面先各留一份，裝好之後第一次離線就開得起來
  event.waitUntil((async () => {
    const cache = await caches.open(SHELL_CACHE);
    for (const [url, key] of [[SCOPE, SHELF_SHELL_KEY], [SCOPE + "?book=0", READING_SHELL_KEY]]) {
      try {
        const response = await fetch(url);
        if (response.ok) await cache.put(key, response);
      } catch (error) {
        // 沒有留到的那一頁，等下次有網路開它的時候再留
      }
    }
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", event => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("message", event => {
  if (event.data === "sendWhatWasKeptOffline") event.waitUntil(sendQueuedPositionsAndOfflineStretches());
});

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (!request.url.startsWith(SCOPE)) return;
  const path = url.pathname.slice(new URL(SCOPE).pathname.length);
  if (request.method === "POST" && path === PROGRESS_PATH) {
    event.respondWith(sendPositionAndRememberItOrQueueItAndNoteOfflineSignal(request));
    return;
  }
  if (request.method !== "GET") return;
  if (request.mode === "navigate" && path === "") {
    event.respondWith(fetchAndKeepCopyOrUseKeptCopy(request, SHELL_CACHE, shellKeyOf(url)));
    return;
  }
  if (BOOK_PATTERN.test(path)) {
    event.respondWith(bookFromServerOrKeptCopyWithRememberedPosition(request));
    return;
  }
  if (KEPT_DATA_PATTERN.test(path)) {
    event.respondWith(fetchAndKeepCopyOrUseKeptCopy(request, DATA_CACHE, request.url));
    return;
  }
  const volumeContent = VOLUME_CONTENT_PATTERN.exec(path);
  if (volumeContent) event.respondWith(volumeContentFromServerOrDownload(request, volumeContent[1]));
});
