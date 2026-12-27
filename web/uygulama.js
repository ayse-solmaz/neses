// neses arayüzü: sohbeti tutar, sunucuya yollar, gelen sesleri çalar.
const $ = (s) => document.querySelector(s);
const durum = { gecmis: [], ses: localStorage.getItem("ses") || "", hiz: Number(localStorage.getItem("hiz") || 1), mesgul: false };
let calan = null;

const sure = (s) => `${Math.floor(s / 60)}.${String(Math.floor(s % 60)).padStart(2, "0")}`;
// "piper:tr_TR-dfki-medium" -> "dfki"
const sesAdi = (id) => {
  const ad = (id || "").split(":")[1] || id;
  return /^[a-z]{2}_[A-Z]{2}-/.test(ad) ? ad.split("-")[1] : ad;
};

function el(etiket, ozellik = {}, ...cocuklar) {
  const e = document.createElement(etiket);
  for (const [k, v] of Object.entries(ozellik)) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  e.append(...cocuklar.filter((c) => c != null));
  return e;
}
const ikon = (ad) => {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("class", "ik");
  s.setAttribute("aria-hidden", "true");
  const u = document.createElementNS("http://www.w3.org/2000/svg", "use");
  u.setAttribute("href", `#ik-${ad}`);
  s.append(u);
  return s;
};

function uyar(metin) {
  const u = $("#uyari");
  u.textContent = metin || "";
  u.hidden = !metin;
}

// ---------- durum: modeller, sesler, motorlar ----------
async function yukle() {
  let d;
  try {
    d = await (await fetch("/api/durum")).json();
  } catch {
    uyar("sunucuya ulaşılamadı. terminalde sunucunun çalıştığına bak.");
    return;
  }
  uyar(d.ollama_hata);
  const sec = $("#model");
  const kayitli = localStorage.getItem("model");
  sec.replaceChildren(...d.modeller.map((m) => el("option", { value: m }, m)));
  sec.value = d.modeller.includes(kayitli) ? kayitli : d.varsayilan || "";
  $("#kaynak [data-ad]").textContent = d.kaynak ? `${d.kaynak.ad} üzerinden.` : "sunucu bulunamadı.";
  sesleriCiz(d.sesler);
  gecmisiCiz(d.gecmis);
}

function sesleriCiz(sesler) {
  const kutu = $("#sesler");
  if (!sesler.find((s) => s.id === durum.ses)) durum.ses = sesler[0]?.id || "";
  kutu.replaceChildren(
    ...sesler.map((s) =>
      el("button", {
        class: "pick", type: "button", role: "radio", "aria-checked": String(s.id === durum.ses),
        onclick: () => { durum.ses = s.id; localStorage.setItem("ses", s.id); sesleriCiz(sesler); },
      }, s.ad)
    )
  );
  $("#ses-bos").hidden = sesler.length > 0;
}

function gecmisiCiz(liste) {
  const kutu = $("#gecmis");
  if (!liste.length) {
    kutu.replaceChildren(el("p", { class: "t-small" }, "ürettiğin sesler burada durur."));
    return;
  }
  kutu.replaceChildren(
    ...liste.slice(0, 5).map((k) => {
      const ses = new Audio(k.url);
      const dugme = el("button", { class: "yuvarlak mini", type: "button", "aria-label": "dinle" }, ikon("oynat"));
      dugme.addEventListener("click", () => cal(ses, dugme));
      return el("div", { class: "satir" }, dugme, el("p", { class: "keep-case", title: k.metin }, k.metin),
        el("a", { href: k.url, download: `${k.id}.wav`, "aria-label": "indir", class: "yuvarlak mini" }, ikon("indir")));
    })
  );
}

// ---------- çalma ----------
function cal(ses, dugme, guncelle) {
  if (calan && calan.ses !== ses) { calan.ses.pause(); calan.dugme.setAttribute("aria-pressed", "false"); calan.dugme.replaceChildren(ikon("oynat")); }
  if (ses.paused) {
    ses.play();
    dugme.setAttribute("aria-pressed", "true");
    dugme.replaceChildren(ikon("durdur"));
    calan = { ses, dugme };
  } else {
    ses.pause();
  }
  ses.onpause = ses.onended = () => { dugme.setAttribute("aria-pressed", "false"); dugme.replaceChildren(ikon("oynat")); };
  if (guncelle) ses.ontimeupdate = guncelle;
}

function sesKarti(k) {
  const ses = new Audio(k.url);
  const cubuk = 48;
  // dalga: dosyanın kendisinden hesaplanır, yüklenene kadar düz çizgi
  const dalga = el("div", { class: "dalga", role: "slider", "aria-label": "konum", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": "0", tabindex: "0" });
  for (let i = 0; i < cubuk; i++) dalga.append(el("i", { style: "height:12%" }));
  dalgaHesapla(k.url, cubuk).then((h) => h.forEach((v, i) => (dalga.children[i].style.height = `${Math.max(10, v * 100)}%`)));

  const zaman = el("time", {}, sure(k.sure));
  const dugme = el("button", { class: "oynat", type: "button", "aria-label": "dinle", "aria-pressed": "false" }, ikon("oynat"));
  const guncelle = () => {
    const oran = ses.duration ? ses.currentTime / ses.duration : 0;
    [...dalga.children].forEach((c, i) => c.classList.toggle("dolu", i / cubuk < oran));
    dalga.setAttribute("aria-valuenow", Math.round(oran * 100));
    zaman.textContent = sure(ses.paused && oran === 0 ? k.sure : ses.currentTime);
  };
  dugme.addEventListener("click", () => cal(ses, dugme, guncelle));
  dalga.addEventListener("click", (e) => {
    const r = dalga.getBoundingClientRect();
    ses.currentTime = ((e.clientX - r.left) / r.width) * (ses.duration || k.sure);
    guncelle();
  });
  dalga.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight") ses.currentTime += 1;
    if (e.key === "ArrowLeft") ses.currentTime -= 1;
    guncelle();
  });
  ses.addEventListener("ended", () => { ses.currentTime = 0; guncelle(); });

  return el("div", { class: "ses-kart enter" },
    el("div", { class: "calar" }, dugme, dalga, zaman,
      el("a", { href: k.url, download: `${k.id}.wav`, class: "yuvarlak", "aria-label": "indir" }, ikon("indir"))),
    el("p", { class: "alinti" }, k.metin),
    el("div", { class: "bilgi" },
      el("span", { class: "badge" }, sesAdi(k.ses)),
      el("span", { class: "badge" }, `${Number(k.hiz).toFixed(2).replace(/0$/, "")}×`),
      el("span", { class: "badge" }, `${k.uretim} sn'de üretildi`)));
}

async function dalgaHesapla(url, n) {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const veri = await ctx.decodeAudioData(await (await fetch(url)).arrayBuffer());
    const kanal = veri.getChannelData(0);
    const adim = Math.floor(kanal.length / n);
    const tepe = [];
    for (let i = 0; i < n; i++) {
      let m = 0;
      for (let j = i * adim; j < (i + 1) * adim; j += 16) m = Math.max(m, Math.abs(kanal[j]));
      tepe.push(m);
    }
    ctx.close();
    const enBuyuk = Math.max(...tepe) || 1;
    return tepe.map((v) => v / enBuyuk);
  } catch {
    return Array(n).fill(0.3);
  }
}

// ---------- sohbet ----------
const log = $("#log");
function ekle(dugum) {
  $("#bos")?.remove();
  log.append(dugum);
  log.scrollTop = log.scrollHeight;
}

async function gonder(metin) {
  metin = metin.trim();
  if (!metin || durum.mesgul) return;
  const model = $("#model").value;
  if (!model) { uyar("önce bir sohbet modeli gerekli. ollama'yı ya da lm studio gibi bir programı açıp sayfayı yenile."); return; }
  uyar("");
  durum.mesgul = true;
  $("#form .gonder").disabled = true;
  $("#oneri").hidden = true;
  ekle(el("p", { class: "msg me enter" }, metin));
  durum.gecmis.push({ role: "user", content: metin });

  const bekle = el("div", { class: "think dusunuyor", role: "status" },
    el("span", { class: "o h", "aria-hidden": "true" }), el("p", { class: "t-small" }, "düşünüyor…"));
  ekle(bekle);

  try {
    const r = await fetch("/api/sohbet", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mesajlar: durum.gecmis, model, ses: durum.ses, hiz: durum.hiz }),
    });
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || "olmadı");
    durum.gecmis.push(...d.yeni);
    bekle.remove();
    d.sesler.forEach((k) => ekle(sesKarti(k)));
    const son = [...d.yeni].reverse().find((m) => m.role === "assistant" && m.content?.trim());
    if (son) ekle(el("p", { class: "msg enter" }, son.content.trim()));
    if (d.sesler.length) yukle();
  } catch (e) {
    bekle.remove();
    durum.gecmis.pop();
    uyar(`${e.message} mesajın kutuda duruyor, tekrar gönderebilirsin.`);
    $("#girdi").value = metin;
  } finally {
    durum.mesgul = false;
    $("#form .gonder").disabled = false;
  }
}

$("#form").addEventListener("submit", (e) => {
  e.preventDefault();
  const g = $("#girdi");
  const metin = g.value;
  g.value = "";
  g.style.height = "";
  gonder(metin);
});
$("#girdi").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#form").requestSubmit(); }
});
$("#girdi").addEventListener("input", (e) => {
  e.target.style.height = "";
  e.target.style.height = `${Math.min(200, e.target.scrollHeight)}px`;
});
$("#oneri").addEventListener("click", (e) => { if (e.target.matches("button")) gonder(e.target.textContent); });
$("#yeni").addEventListener("click", () => {
  durum.gecmis = [];
  log.replaceChildren();
  location.reload();
});
$("#model").addEventListener("change", (e) => localStorage.setItem("model", e.target.value));

// ---------- ayarlar ----------
const hiz = $("#hiz");
hiz.value = durum.hiz;
const hizYaz = () => ($("#hiz-deger").textContent = `${Number(hiz.value).toFixed(2).replace(/0$/, "")}×`);
hizYaz();
hiz.addEventListener("input", () => { durum.hiz = Number(hiz.value); localStorage.setItem("hiz", hiz.value); hizYaz(); });

$("#yan-ac").addEventListener("click", () => $("#yan").classList.add("acik"));
$("#yan-kapat").addEventListener("click", () => $("#yan").classList.remove("acik"));

const klon = $("#klon");
$("#klon-ac").addEventListener("click", () => klon.showModal());
$("#klon-kapat").addEventListener("click", () => klon.close());
$("#klon-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const dugme = $("#klon-gonder");
  dugme.disabled = true;
  dugme.textContent = "ekleniyor…";
  $("#klon-hata").textContent = "";
  try {
    const r = await fetch("/api/klon", { method: "POST", body: new FormData(e.target) });
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || "olmadı");
    durum.ses = d.id;
    localStorage.setItem("ses", d.id);
    sesleriCiz(d.sesler);
    e.target.reset();
    klon.close();
  } catch (err) {
    $("#klon-hata").textContent = `${err.message}. dosyayı kontrol edip tekrar dene.`;
  } finally {
    dugme.disabled = false;
    dugme.textContent = "sesi ekle";
  }
});

// ---------- sohbet modelinin kaynağı ----------
const llm = $("#llm");
function llmTur(tur) {
  for (const p of llm.querySelectorAll("[data-tur]")) p.setAttribute("aria-checked", String(p.dataset.tur === tur));
  for (const b of llm.querySelectorAll("[data-acik]")) b.hidden = b.dataset.acik !== tur;
  llm.dataset.tur = tur;
}
async function llmAc() {
  $("#llm-hata").textContent = "";
  try {
    const a = await (await fetch("/api/ayarlar/llm")).json();
    llmTur(a.tur);
    $("#llm-form").adres.value = a.adres || "";
    $("#llm-anahtar-not").hidden = !a.anahtar_var;
  } catch { llmTur("otomatik"); }
  llm.showModal();
}
$("#llm-ac").addEventListener("click", llmAc);
$("#llm-kapat").addEventListener("click", () => llm.close());
llm.querySelector("[role=radiogroup]").addEventListener("click", (e) => { const p = e.target.closest("[data-tur]"); if (p) llmTur(p.dataset.tur); });
$("#llm-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  const dugme = f.querySelector("[type=submit]");
  dugme.disabled = true;
  dugme.textContent = "deneniyor…";
  $("#llm-hata").textContent = "";
  try {
    const r = await fetch("/api/ayarlar/llm", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tur: llm.dataset.tur, adres: f.adres.value, anahtar: f.anahtar.value }),
    });
    const d = await r.json();
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "adres okunamadı");
    f.anahtar.value = "";
    llm.close();
    if (typeof girisAdimlari === "function" && !$("#giris").hidden) await yenile();
    yukle();
  } catch (err) {
    $("#llm-hata").textContent = `${err.message}.`;
  } finally {
    dugme.disabled = false;
    dugme.textContent = "kaydet ve dene";
  }
});

// ---------- başka uygulamalardan kullanma ----------
const bagla = $("#bagla");
$("#bagla-ac").addEventListener("click", async () => {
  try {
    const d = await (await fetch("/api/baglanti")).json();
    $("#bagla-mcp").textContent = `claude mcp add --transport http neses ${d.mcp}`;
    $("#bagla-mcp-adres").textContent = d.mcp;
    $("#bagla-openai").textContent = d.openai;
  } catch { /* adresler boş kalır */ }
  bagla.showModal();
});
$("#bagla-kapat").addEventListener("click", () => bagla.close());
bagla.addEventListener("click", async (e) => {
  const d = e.target.closest("[data-kopyala]");
  if (!d) return;
  await navigator.clipboard.writeText($(`#${d.dataset.kopyala}`).textContent);
  d.replaceChildren(ikon("tamam"));
  setTimeout(() => d.replaceChildren(ikon("kopyala")), 1500);
});

// ---------- sekmeler: stüdyo ve mağaza ----------
function git(ad) {
  for (const t of document.querySelectorAll(".sekmeler [role=tab]")) {
    const secili = t.dataset.git === ad;
    t.setAttribute("aria-selected", String(secili));
    $(`#${t.getAttribute("aria-controls")}`).hidden = !secili;
  }
  $("#yeni").hidden = ad !== "studyo";
  $("#yan").classList.remove("acik");
  if (ad === "magaza") magazaYukle();
  else yukle();
}
document.addEventListener("click", (e) => {
  const hedef = e.target.closest("[data-git]");
  if (hedef) git(hedef.dataset.git);
});

yukle();
