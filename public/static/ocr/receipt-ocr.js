const amount = document.getElementById("partial-amount");
const receipt = document.querySelector('input[name="receipt"]');
const status = document.getElementById("ocr-status");
const asset = (name) => new URL(name, import.meta.url).href;
let library;
let selection = 0;

function loadLibrary() {
  if (!library) {
    library = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = asset("tesseract.min.js");
      script.onload = () => resolve(window.Tesseract);
      script.onerror = reject;
      document.head.append(script);
    }).catch((error) => {
      library = undefined;
      throw error;
    });
  }
  return library;
}

function findAmount(text) {
  const amounts = new Set();
  for (const match of text.matchAll(/(?:ARS|\$)[ \t]*((?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{2})?)(?![\d.,])/gi)) {
    const [whole, fraction = "00"] = match[1].replaceAll(".", "").split(",");
    const cents = Number(whole) * 100 + Number(fraction);
    if (Number.isSafeInteger(cents) && cents > 0) amounts.add(cents);
  }
  return amounts.size === 1 ? [...amounts][0] : null;
}

receipt.addEventListener("change", async () => {
  const current = ++selection;
  const file = receipt.files[0];
  if (!file) return;
  const previous = amount.value;
  status.textContent = "Leyendo el comprobante… También podés ingresar el importe manualmente.";
  let worker;
  try {
    const tesseract = await loadLibrary();
    worker = await tesseract.createWorker("spa", 1, {
      workerPath: asset("worker.min.js"),
      corePath: asset("tesseract-core-lstm.wasm.js"),
      langPath: new URL(".", import.meta.url).href
    });
    const { data } = await worker.recognize(file);
    if (current !== selection) return;
    if (amount.value !== previous) {
      status.textContent = "Revisá que el importe ingresado coincida con la captura.";
      return;
    }
    const detected = findAmount(data.text);
    if (detected && detected <= Number(amount.dataset.balance)) {
      amount.value = (detected / 100).toFixed(2).replace(".", ",");
      status.textContent = "Importe sugerido según la captura. Revisalo antes de enviar.";
    } else {
      status.textContent = "Ingresá el importe que figura en el comprobante.";
    }
  } catch {
    if (current === selection) status.textContent = "Ingresá el importe que figura en el comprobante.";
  } finally {
    if (worker) await worker.terminate();
  }
});
