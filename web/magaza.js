// neses modeller sayfası ve giriş ekranı. uygulama.js'teki $, el, ikon ve yukle'yi kullanır.
const magaza = { liste: null, makine: null, ollamaVar: false, yokla: null, ornek: null };
const ONERILEN_SES = "piper-dfki";
const ONERILEN_DIL = "qwen3.5-4b";

const boyutYaz = (b) => (!b ? "" : b >= 1e9 ? `${(b / 1e9).toFixed(1).replace(".0", "")} gb` : `${Math.max(1, Math.round(b / 1e6))} mb`);
const kalanYaz = (g) => {
  if (!g.hiz || !g.toplam) return "";
  const sn = (g.toplam - g.inen) / g.hiz;
  return sn < 60 ? "1 dakikadan az" : `${Math.round(sn / 60)} dk kaldı`;
};
const aktifMi = (g) => g && ["bekliyor", "kuruluyor", "iniyor", "dogruluyor"].includes(g.durum);
const kurulumYazi = (g) => `${g.adim || "ses motoru kuruluyor"}…`;

async function magazaVeri() {
  const r = await fetch("/api/magaza");
  if (!r.ok) throw new Error("model listesi açılmadı");
  const d = await r.json();
  magaza.liste = d.modeller;
  magaza.makine = d.makine;
  magaza.ollamaVar = d.ollama_var;
  try { magaza.kaynak = (await (await fetch("/api/durum")).json()).kaynak; } catch { magaza.kaynak = null; }
  return d;
}

// ---------- modeller sayfası ----------
async function magazaYukle() {
  const hata = $("#magaza-hata");
  hata.hidden = true;
  if (!magaza.liste) iskeletCiz();
  try {
    await magazaVeri();
  } catch {
    hata.textContent = "model listesi açılmadı. uygulamayı kapatıp yeniden aç.";
    hata.hidden = false;
    return;
  }
  const m = magaza.makine;
  $("#makine").textContent = [`${m.bellek_gb} gb bellek`, m.ekran_karti.toLowerCase().replace(/\(r\)|\(tm\)/g, ""), `${m.bos_gb} gb boş alan`].filter(Boolean).join(" · ");
  $("#ollama-yok").hidden = magaza.ollamaVar;
  kartlariCiz();
  yoklamayiAyarla();
}

function iskeletCiz() {
  const kart = () => el("article", { class: "glass card model-kart iskelet", "aria-hidden": "true" },
    el("span", { class: "skeleton", style: "width:55%" }), el("span", { class: "skeleton", style: "width:85%" }), el("span", { class: "skeleton", style: "width:40%" }));
  $("#k-ses").replaceChildren(kart(), kart(), kart());
  $("#k-dil").replaceChildren(kart(), kart());
}

function kartlariCiz() {
  $("#k-ses").replaceChildren(...magaza.liste.filter((m) => m.tur === "ses").map(kart), ekleKarti());
  $("#k-dil").replaceChildren(...magaza.liste.filter((m) => m.tur === "dil").map(kart));
}

// ses listesinin sonunda: listede olmayan bir sesi eklemek için kart
function ekleKarti() {
  return el("button", { class: "card model-kart ekle-kart", type: "button", onclick: () => { $("#ozel-hata").textContent = ""; $("#ses-ekle").showModal(); } },
    el("span", { class: "karo hafif" }, ikon("yeni")),
    el("div", {}, el("p", { class: "t-card" }, "listede olmayan bir ses ekle"), el("p", { class: "t-small" }, "hugging face'teki bir sesi adresiyle getir")));
}

function kart(m) {
  const g = m.gorev;
  const rozetler = el("div", { class: "bilgi" },
    m.boyut ? el("span", { class: "badge" }, boyutYaz(m.boyut)) : null,
    m.kurulu ? null : el("span", { class: `badge badge-${m.rozet.tur}` }, m.rozet.yazi),
    m.klon ? el("span", { class: "badge" }, "ses klonu") : null,
    m.tur === "ses" && !m.ticari ? el("span", { class: "badge", title: m.lisans }, "kişisel kullanım") : null);

  const ust = el("div", { class: "ust-satir" },
    el("div", {}, el("p", { class: "t-card" }, m.ad), el("p", { class: "t-small" }, m.aciklama)),
    m.ornek_url ? ornekDugme(m) : null);

  return el("article", { class: "glass card model-kart", "data-id": m.id }, ust, rozetler, altKisim(m, g));
}

function altKisim(m, g) {
  if (aktifMi(g) && g.durum === "kuruluyor") {
    return el("div", { class: "alt" },
      el("div", { class: "ilerleme", role: "progressbar", "aria-label": `${m.ad} ses motoru kuruluyor` },
        el("p", { class: "t-label" }, el("span", {}, kurulumYazi(g)), el("span", {}, "bir kez olur")),
        el("div", { class: "cubuk-bar belirsiz" }, el("i"))),
      el("button", { class: "yuvarlak mini", type: "button", "aria-label": "durdur", onclick: () => islem(m.id, "durdur") }, ikon("durdur")));
  }
  if (aktifMi(g)) {
    const oran = g.toplam ? Math.min(100, (g.inen / g.toplam) * 100) : 0;
    const yazi = g.durum === "dogruluyor" ? "doğrulanıyor…" : g.durum === "bekliyor" ? "başlıyor…" : `%${Math.floor(oran)} · ${boyutYaz(g.inen) || "0 mb"} / ${boyutYaz(g.toplam)}`;
    return el("div", { class: "alt" },
      el("div", { class: "ilerleme", role: "progressbar", "aria-label": `${m.ad} iniyor`, "aria-valuenow": String(Math.floor(oran)), "aria-valuemin": "0", "aria-valuemax": "100" },
        el("p", { class: "t-label" }, el("span", {}, yazi), el("span", {}, kalanYaz(g))),
        el("div", { class: "cubuk-bar" }, el("i", { style: `width:${oran}%` }))),
      el("button", { class: "yuvarlak mini", type: "button", "aria-label": "durdur", onclick: () => islem(m.id, "durdur") }, ikon("durdur")));
  }
  if (m.kurulu) {
    return el("div", { class: "alt" },
      el("span", { class: "badge badge-ok" }, ikon("tamam"), "kurulu"),
      m.motor_hazir ? null : el("span", { class: "not" }, m.tur === "dil" ? "ollama kapalı" : "motoru kurulu değil"),
      el("button", { class: "btn btn-ghost btn-sm", type: "button", style: "margin-left:auto;flex:none", onclick: () => sil(m) }, "sil"));
  }
  const etiket = g?.durum === "durdu" ? "devam et" : g?.durum === "hata" ? "tekrar dene" : "indir";
  const kapali = m.tur === "dil" && !magaza.ollamaVar;
  return el("div", { class: "alt", style: g?.durum === "hata" ? "flex-wrap:wrap" : "" },
    g?.durum === "hata" ? el("p", { class: "not", style: "flex-basis:100%;color:var(--danger)" }, g.hata) : null,
    el("button", { class: "btn btn-secondary btn-sm", type: "button", disabled: kapali ? "" : null, onclick: () => islem(m.id, "indir") },
      ikon("indir"), etiket));
}

function ornekDugme(m) {
  const d = el("button", { class: "yuvarlak mini", type: "button", "aria-label": `${m.ad} örneğini dinle`, "aria-pressed": "false" }, ikon("oynat"));
  d.addEventListener("click", () => {
    if (!magaza.ornek || magaza.ornek.src !== m.ornek_url) magaza.ornek = new Audio(m.ornek_url);
    cal(magaza.ornek, d);
  });
  return d;
}

async function islem(id, ne) {
  try {
    const r = await fetch(`/api/magaza/${encodeURIComponent(id)}/${ne}`, { method: "POST" });
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || "olmadı");
    if (ne === "indir") gorevGuncelle(id, d);
  } catch (e) {
    gorevGuncelle(id, { id, durum: "hata", hata: `${e.message}.`, inen: 0, toplam: 0, hiz: 0 });
  }
  yoklamayiAyarla();
}

async function sil(m) {
  if (!confirm(`${m.ad} bilgisayarından silinsin mi? ${boyutYaz(m.boyut)} yer açılır, istersen sonra yeniden indirirsin.`)) return;
  const r = await fetch(`/api/magaza/${encodeURIComponent(m.id)}`, { method: "DELETE" });
  if (!r.ok) {
    $("#magaza-hata").textContent = (await r.json()).detail || "silinemedi.";
    $("#magaza-hata").hidden = false;
  }
  await yenile();
}

function gorevGuncelle(id, g) {
  const m = magaza.liste?.find((x) => x.id === id);
  if (!m) return;
  m.gorev = g;
  for (const yer of document.querySelectorAll(`[data-id="${CSS.escape(id)}"]`)) {
    if (yer.classList.contains("model-kart")) yer.replaceWith(kart(m));
  }
  girisAdimlari();
}

// indirme sürerken ilerlemeyi sor, bitince listeyi yenile
function yoklamayiAyarla() {
  const surenVar = magaza.liste?.some((m) => aktifMi(m.gorev));
  if (surenVar && !magaza.yokla) magaza.yokla = setInterval(yokla, 800);
  if (!surenVar && magaza.yokla) { clearInterval(magaza.yokla); magaza.yokla = null; }
}

async function yokla() {
  let gorevler;
  try { gorevler = await (await fetch("/api/magaza/ilerleme")).json(); } catch { return; }
  let biten = false;
  for (const [id, g] of Object.entries(gorevler)) {
    const m = magaza.liste.find((x) => x.id === id);
    if (!m) continue;
    if (aktifMi(m.gorev) && g.durum === "bitti") biten = true;
    gorevGuncelle(id, g);
  }
  if (biten) await yenile();
  yoklamayiAyarla();
}

async function yenile() {
  await magazaVeri();
  if (!$("#v-magaza").hidden) kartlariCiz();
  girisAdimlari();
  yukle();
}

$("#ozel-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const dugme = e.target.querySelector("[type=submit]");
  const hata = $("#ozel-hata");
  dugme.disabled = true;
  dugme.textContent = "bakılıyor…";
  hata.textContent = "";
  try {
    const r = await fetch("/api/magaza/ozel", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ adres: e.target.adres.value }) });
    const d = await r.json();
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "adres okunamadı");
    e.target.reset();
    $("#ses-ekle").close();
    await yenile();
  } catch (err) {
    hata.textContent = `${err.message}.`;
  } finally {
    dugme.disabled = false;
    dugme.textContent = "listeye ekle";
  }
});
$("#ses-ekle-kapat").addEventListener("click", () => $("#ses-ekle").close());

// ---------- giriş ekranı ----------
function adimYaz(id, yazi, sag) {
  const a = $(`#${id}`);
  a.querySelector("[data-yazi]").textContent = yazi;
  a.querySelector("[data-sag]").replaceChildren(...[sag].flat().filter(Boolean));
}
const tik = () => el("span", { class: "tik", "aria-label": "hazır" }, ikon("tamam"));

function girisAdimlari() {
  if ($("#giris").hidden || !magaza.liste) return;
  const mk = magaza.makine;
  adimYaz("adim-pc", `${mk.bellek_gb} gb bellek, ${mk.bos_gb} gb boş alan`, tik());

  const ses = magaza.liste.find((m) => m.id === ONERILEN_SES);
  const sesHazir = magaza.liste.some((m) => m.tur === "ses" && m.kurulu && m.motor_hazir);
  const sesYazi = sesHazir ? "türkçe ses hazır" : [ses.ad, boyutYaz(ses.boyut), ses.rozet.yazi].filter(Boolean).join(" · ");
  if (sesHazir || aktifMi(ses.gorev)) adimSatiri("adim-ses", ses, sesYazi, sesHazir);
  else adimYaz("adim-ses", ses.gorev?.durum === "hata" ? ses.gorev.hata : sesYazi, null);

  const dil = magaza.liste.find((m) => m.id === ONERILEN_DIL);
  if (magaza.kaynak && magaza.kaynak.tur !== "ollama") {
    adimYaz("adim-dil", `${magaza.kaynak.ad} bulundu, onu kullanacağız`, tik());
  } else if (!magaza.ollamaVar) {
    adimYaz("adim-dil", "ollama'yı kur ya da lm studio gibi bir programı aç",
      [el("a", { class: "btn btn-secondary btn-sm", href: "https://ollama.com/download", target: "_blank", rel: "noopener" }, "ollama'yı indir"),
        el("button", { class: "btn btn-ghost btn-sm", type: "button", onclick: llmAc }, "başka program")]);
  } else {
    const dilHazir = magaza.liste.some((m) => m.tur === "dil" && m.kurulu);
    adimSatiri("adim-dil", dil, dilHazir ? "sohbet modeli hazır" : [dil.ad, boyutYaz(dil.boyut)].filter(Boolean).join(" · "), dilHazir);
  }
  anaDugme(ses, sesHazir);
}

// ana düğme o an yapılacak işi söyler: sesi indir → iniyor → başla
function anaDugme(ses, sesHazir) {
  const d = $("#basla");
  const g = ses.gorev;
  const iniyor = !sesHazir && aktifMi(g);
  d.removeAttribute("aria-busy");
  d.disabled = false;
  if (sesHazir) d.textContent = "başla";
  else if (iniyor) {
    d.textContent = g.durum === "dogruluyor" ? "doğrulanıyor…" : `iniyor · %${g.toplam ? Math.floor((g.inen / g.toplam) * 100) : 0}`;
    d.setAttribute("aria-busy", "true");
    d.disabled = true;
  } else if (g?.durum === "hata") d.textContent = "tekrar dene";
  else if (g?.durum === "durdu") d.textContent = "indirmeye devam et";
  else d.textContent = ["türkçe sesi indir", boyutYaz(ses.boyut)].filter(Boolean).join(" · ");
  d.dataset.is = sesHazir ? "basla" : "indir";
  $("#gec").hidden = sesHazir;
}

function adimSatiri(adimId, m, yazi, hazir) {
  if (hazir) return adimYaz(adimId, yazi, tik());
  const g = m.gorev;
  if (aktifMi(g)) {
    const oran = g.toplam ? Math.floor((g.inen / g.toplam) * 100) : 0;
    adimYaz(adimId, g.durum === "kuruluyor" ? kurulumYazi(g) : g.durum === "dogruluyor" ? "doğrulanıyor…" : `iniyor · %${oran} ${kalanYaz(g) ? "· " + kalanYaz(g) : ""}`,
      el("button", { class: "yuvarlak mini", type: "button", "aria-label": "durdur", onclick: () => islem(m.id, "durdur") }, ikon("durdur")));
    return;
  }
  const etiket = g?.durum === "hata" ? "tekrar dene" : g?.durum === "durdu" ? "devam et" : "indir";
  adimYaz(adimId, g?.durum === "hata" ? g.hata : yazi,
    el("button", { class: "btn btn-secondary btn-sm", type: "button", onclick: () => islem(m.id, "indir") }, etiket));
}

async function girisAc() {
  $("#giris").hidden = false;
  $("#uygulama").inert = true;
  try {
    await magazaVeri();
  } catch {
    adimYaz("adim-pc", "sunucuya ulaşılamadı. uygulamayı kapatıp yeniden aç.", null);
    return;
  }
  girisAdimlari();
  yoklamayiAyarla();
}

function girisKapat() {
  localStorage.setItem("neses-giris", "tamam");
  $("#giris").hidden = true;
  $("#uygulama").inert = false;
  yukle();
}
$("#basla").addEventListener("click", () => ($("#basla").dataset.is === "indir" ? islem(ONERILEN_SES, "indir") : girisKapat()));
$("#gec").addEventListener("click", girisKapat);

if (!localStorage.getItem("neses-giris")) girisAc();
