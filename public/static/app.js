const page = document.querySelector("main[data-page]")?.dataset.page;
const byId = (id) => document.getElementById(id);
const currency = new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS" });
const money = (value) => currency.format(value / 100);

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (className) node.className = className;
  return node;
}

const iconPaths = {
  shirt: "m8 4-5 3 2 5 3-1v9h8v-9l3 1 2-5-5-3a4 4 0 0 1-8 0z",
  device: "M4 4h16v12H4z M2 20h20 M12 16v4",
  cup: "M4 8h13v6a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5z M17 9h2a2 2 0 0 1 0 4h-2 M3 22h16",
  shoe: "M3 14h5l2-6 4 5 6 2a2 2 0 0 1 1 2v3H3z",
  bag: "M5 8h14l2 13H3z M9 9V6a3 3 0 0 1 6 0v3",
  sparkle: "M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5z",
  qr: "M3 3h6v6H3z M15 3h6v6h-6z M3 15h6v6H3z M15 15h3v3h3 M15 21h3 M21 15v1 M21 21v.01",
  receipt: "M6 3h12v18l-3-2-3 2-3-2-3 2z M9 8h6 M9 12h6",
  check: "m5 12 4 4L19 6",
  box: "M3 7l9-4 9 4v10l-9 4-9-4z M3 7l9 4 9-4 M12 11v10",
  clock: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 7v5l3 2",
  close: "m6 6 12 12 M18 6 6 18",
  arrow: "M5 12h14 M13 6l6 6-6 6",
  plus: "M12 5v14 M5 12h14",
  down: "m6 9 6 6 6-6"
};

function addIcon(node, type) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.classList.add("action-icon");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", iconPaths[type]);
  svg.append(path);
  node.prepend(svg);
  node.classList.add("with-icon");
  return node;
}

function productName(product) {
  return product.name + (product.size ? " · Talle " + product.size : "");
}

function productLabel(product) {
  const label = element("div", undefined, "product-label");
  if (product.image) {
    const photo = element("img");
    photo.src = "/static/productos/" + encodeURIComponent(product.image);
    photo.alt = "";
    photo.loading = "lazy";
    label.append(photo);
  } else {
    const icon = Object.hasOwn(iconPaths, product.category_icon) ? product.category_icon : "box";
    label.append(addIcon(element("span", undefined, "product-pictogram"), icon));
  }
  label.append(element("strong", product.name));
  return label;
}

function action(label, callback, className) {
  const button = element("button", label, className);
  button.type = "button";
  button.addEventListener("click", callback);
  return button;
}

function renderProducts(container, products, selection, buttonLabel, onClick, unavailable, emptyText) {
  const categories = new Map();
  for (const product of products) {
    const category = product.category || "Sin categoría";
    if (!categories.has(category)) categories.set(category, new Map());
    const models = categories.get(category);
    if (!models.has(product.name)) models.set(product.name, []);
    models.get(product.name).push(product);
  }

  const blocks = [];
  const sorted = [...categories].sort(([a], [b]) =>
    Number(a === "Sin categoría") - Number(b === "Sin categoría") || a.localeCompare(b, "es"));
  for (const [category, models] of sorted) {
    const block = element("section", undefined, "product-category");
    block.append(element("h3", category));
    for (const [name, variants] of models) {
      const key = JSON.stringify([category, name]);
      const row = element("div", undefined, "line product-option");
      const select = element("select");
      select.setAttribute("aria-label", "Talle de " + name);
      for (const variant of variants) {
        const option = element("option", (variant.size || "Único") + " · " + variant.stock + " u.");
        option.value = variant.id;
        select.append(option);
      }
      let selected = variants.find((variant) => variant.id === selection.get(key))
        || variants.find((variant) => !unavailable(variant)) || variants[0];
      select.value = selected.id;
      const price = element("span");
      const button = action(buttonLabel, () => {
        selection.set(key, selected.id);
        onClick(selected);
      }, "secondary");
      function update() {
        price.textContent = money(selected.unit);
        button.disabled = unavailable(selected);
      }
      select.addEventListener("change", () => {
        selected = variants.find((variant) => variant.id === Number(select.value));
        selection.set(key, selected.id);
        update();
      });
      update();
      const controls = element("div", undefined, "variant-controls");
      if (buttonLabel === "Agregar") addIcon(button, "plus");
      controls.append(price, select);
      if (buttonLabel) controls.append(button);
      row.append(productLabel(variants.find((variant) => variant.image) || variants[0]), controls);
      block.append(row);
    }
    blocks.push(block);
  }
  container.replaceChildren(...(blocks.length ? blocks : [element("p", emptyText)]));
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  if (!response.ok) {
    if (response.status === 401) location.assign("/login");
    const text = await response.text();
    const detail = new DOMParser().parseFromString(text, "text/html").querySelector("p");
    throw new Error(detail?.textContent || "No se pudo completar la operación.");
  }
  return response.status === 204 ? undefined : response.json();
}

const getProducts = () => api("/api/productos");
const post = (url, data) => api(url, {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content
  },
  body: JSON.stringify(data)
});

function report(error) {
  byId("message").textContent = error.message || error;
}

const industrySuggestions = [
  [/consola|video\s*juego|juegos|gaming|gamer/, "device", ["Consolas", "Videojuegos", "Controles", "Accesorios"]],
  [/telefon|celular|smartphone/, "device", ["Celulares", "Fundas", "Protectores de pantalla", "Cargadores y cables", "Auriculares"]],
  [/perfume|fragancia|perfumer/, "sparkle", ["Perfumes", "Body splash", "Muestras y decants", "Sets de regalo", "Aromas para el hogar"]],
  [/bijou|joyer|bisuter/, "sparkle", ["Aros", "Collares", "Pulseras", "Anillos", "Accesorios para el pelo"]],
  [/medias|ropa interior|lenceria|calcetin/, "shirt", ["Medias", "Boxers", "Bombachas", "Corpiños", "Conjuntos"]],
  [/zapatill|calzado|sneaker/, "shoe", ["Zapatillas urbanas", "Zapatillas deportivas", "Calzado infantil", "Accesorios de calzado"]],
  [/indument|ropa|moda/, "shirt", ["Remeras", "Pantalones", "Buzos", "Camperas", "Vestidos"]],
  [/gastro|restau|caf|\bbar\b|panad|comida|rotiseria/, "cup", ["Bebidas", "Comidas", "Combos", "Postres", "Para llevar"]],
  [/tecnolog|electron|informat|comput/, "device", ["Accesorios", "Computación", "Celulares", "Reparaciones"]],
  [/almacen|supermer|kiosco|despensa/, "bag", ["Bebidas", "Alimentos", "Limpieza", "Higiene"]],
  [/servicio|taller|estetica/, "sparkle", ["Servicios", "Repuestos", "Accesorios"]]
];

function categoryKey(text) {
  return text.normalize("NFD").replace(/\p{Diacritic}/gu, "").trim().toLowerCase();
}

async function stockPage() {
  const form = byId("product");
  const fields = form?.elements;
  let selected;
  let categoryFilter = null;
  let products = [];
  let categories = [];
  const selection = new Map();

  function reset() {
    selected = undefined;
    form.reset();
    byId("stock-title").textContent = "Agregar producto";
    byId("cancel").hidden = true;
  }

  function renderFilters() {
    const choices = [["Todas", null], ...categories.map((name) => [name, name])];
    if (products.some((product) => !product.category) || categoryFilter === "") {
      choices.push(["Sin categoría", ""]);
    }
    const buttons = choices.map(([label, value]) => {
      const button = action(label, () => {
        categoryFilter = value;
        for (const [index, control] of buttons.entries()) {
          control.setAttribute("aria-pressed", String(choices[index][1] === categoryFilter));
        }
        render();
      }, "category-filter");
      button.setAttribute("aria-controls", "inventory");
      button.setAttribute("aria-pressed", String(value === categoryFilter));
      return button;
    });
    byId("category-list").replaceChildren(...buttons);
  }

  async function refreshInventory() {
    products = await getProducts();
    renderFilters();
    render();
  }

  function render() {
    const visible = categoryFilter === null ? products
      : products.filter((product) => product.category === categoryFilter);
    renderProducts(byId("inventory"), visible, selection, form ? "Editar" : "", (product) => {
      selected = product;
      fields.name.value = product.name;
      fields.category.value = product.category;
      fields.size.value = product.size;
      fields.price.value = (product.unit / 100).toFixed(2);
      fields.stock.value = product.stock;
      byId("stock-title").textContent = "Editar producto";
      byId("cancel").hidden = false;
      fields.name.focus();
    }, () => false, categoryFilter === null
      ? "Todavía no hay productos." : "No hay productos en esta categoría.");
  }

  byId("cancel")?.addEventListener("click", reset);
  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const save = form.querySelector("button");
    save.disabled = true;
    try {
      await post("/api/productos", {
        id: selected?.id,
        expectedStock: selected?.stock,
        name: fields.name.value,
        category: fields.category.value,
        size: fields.size.value,
        price: fields.price.value,
        stock: Number(fields.stock.value)
      });
      reset();
      await refreshInventory();
      report("Producto guardado.");
    } catch (error) {
      report(error);
    } finally {
      save.disabled = false;
    }
  });
  const categoryForm = byId("category-form");
  const industry = document.querySelector('#setup-form input[name="industry"]');
  function renderSuggestions() {
    if (!industry) return;
    const section = byId("category-suggestions");
    const match = industrySuggestions.find(([pattern]) => pattern.test(categoryKey(industry.value)));
    const existing = new Set(categories.map(categoryKey));
    const suggestions = match && categories.length < 10
      ? match[2].filter((name) => !existing.has(categoryKey(name))) : [];
    const buttons = suggestions.map((name) => action("+ " + name, () => {
      categoryForm.elements.categoryName.value = name;
      categoryForm.elements.icon.value = match[1];
      categoryForm.elements.categoryName.focus();
    }, "secondary"));
    const list = byId("category-suggestion-list");
    list.replaceChildren(...buttons);
    if (industry.value.trim() && !match && categories.length < 10) {
      list.append(element("small", "Todavía no hay sugerencias para este rubro. Podés crear tus categorías debajo."));
    }
    section.hidden = !list.childElementCount;
  }
  industry?.addEventListener("input", renderSuggestions);
  async function loadCategories(value = "") {
    categories = await api("/api/categorias");
    if (!form) return;
    byId("category-count").textContent = categories.length + " de 10 categorías";
    categoryForm.querySelector("button").disabled = categories.length >= 10;
    const options = ["", ...categories].map((name) => {
      const option = element("option", name || (fields.category.required ? "Elegí una categoría" : "Sin categoría"));
      option.value = name;
      return option;
    });
    fields.category.replaceChildren(...options);
    fields.category.value = value;
    renderSuggestions();
  }

  if (categoryForm) {
    categoryForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = categoryForm.querySelector("button");
      button.disabled = true;
      try {
        const added = await post("/api/categorias", { name: categoryForm.elements.categoryName.value, icon: categoryForm.elements.icon.value });
        await loadCategories(added.name);
        renderFilters();
        categoryForm.reset();
        report("Categoría creada.");
      } catch (error) {
        report(error);
      } finally {
        button.disabled = categories.length >= 10;
      }
    });
  }
  await loadCategories();
  await refreshInventory();
}

function saleBreakdown(sale) {
  const summary = element("div", undefined, "stack");
  for (const item of sale.items) {
    const line = element("div", undefined, "line");
    line.append(element("span", item.quantity + " × " + productName(item)),
      element("strong", money(item.quantity * item.unit)));
    summary.append(line);
  }
  const total = element("div", undefined, "total");
  total.append(element("span", "Total de la venta"), element("strong", money(sale.total)));
  summary.append(total);
  return summary;
}

function hideQr() {
  const qr = byId("qr");
  qr.hidden = true;
  delete qr.dataset.saleId;
}

function setQrStatus(received) {
  const status = byId("qr").querySelector(".qr-status");
  const label = received ? "Comprobante recibido" : "Esperando comprobante";
  if (status.textContent !== label) status.textContent = label;
}

function showQr(sale) {
  const image = element("img");
  image.src = "data:image/png;base64," + sale.qr;
  image.alt = "Código QR de la venta " + sale.id;
  const link = element("a", "Abrir venta #" + sale.id);
  link.href = new URL(sale.link).pathname;
  const qr = byId("qr");
  const code = element("div", undefined, "sale-qr");
  const historyLink = element("a", "Ver venta en el historial");
  historyLink.href = "/ventas#sale-" + sale.id;
  addIcon(historyLink, "arrow");
  code.append(image, link);
  if (page === "register") code.append(historyLink);
  const content = element("div", undefined, "qr-layout");
  content.append(saleBreakdown(sale), code);
  const back = action(page === "register" ? "Volver al carrito" : "Cerrar QR", () => {
    hideQr();
    if (page === "register") byId("search").focus();
  }, "secondary");
  qr.replaceChildren(element("h2", "Venta #" + sale.id), content, element("p", undefined, "qr-status"), back);
  setQrStatus(false);
  qr.dataset.saleId = sale.id;
  qr.hidden = false;
  qr.scrollIntoView({ block: "nearest" });
}

const categoryColors = {
  Pantalones: "#00796f",
  Remeras: "#e0aa55",
  Zapatillas: "#638dc0",
  "Sin categoría": "#a383ac"
};

function salesDistribution(counts, units) {
  const card = element("section", undefined, "metric-card distribution");
  card.append(element("h3", "Unidades por tipo"));
  if (!units) {
    card.append(element("p", "Todavía sin datos."));
    return card;
  }

  const ring = element("div", undefined, "sales-ring");
  ring.setAttribute("aria-hidden", "true");
  const center = element("div", undefined, "sales-ring-center");
  center.append(element("strong", units), element("span", "unidades"));
  ring.append(center);
  const legend = element("ul", undefined, "sales-legend");
  const segments = [];
  let cumulative = 0;
  const share = new Intl.NumberFormat("es-AR", { style: "percent", maximumFractionDigits: 1 });
  const extraColors = ["#815746", "#7650a0", "#566b35", "#ba6554", "#456f83"];
  let colorIndex = 0;
  for (const [category, count] of counts) {
    const color = Object.hasOwn(categoryColors, category)
      ? categoryColors[category] : extraColors[colorIndex++ % extraColors.length];
    const start = 100 * cumulative / units;
    cumulative += count;
    segments.push(color + " " + start + "% " + (100 * cumulative / units) + "%");

    const item = element("li");
    const swatch = element("span", undefined, "legend-swatch");
    swatch.style.backgroundColor = color;
    swatch.setAttribute("aria-hidden", "true");
    item.append(swatch, element("span", category),
      element("strong", count + " u. · " + share.format(count / units)));
    legend.append(item);
  }
  ring.style.backgroundImage = "conic-gradient(" + segments.join(", ") + ")";
  card.append(ring, legend);
  return card;
}

function renderDashboard(sales, products) {
  const verified = sales.filter((sale) => sale.verified);
  const categories = new Map(products.map(({ id, category }) => [id, category]));
  const byModel = new Map();
  const byCategory = new Map();
  const bySize = new Map();
  let units = 0;
  let revenue = 0;
  for (const sale of verified) {
    revenue += sale.total;
    for (const item of sale.items) {
      const category = (item.category ?? categories.get(item.product_id)) || "Sin categoría";
      units += item.quantity;
      byModel.set(item.name, (byModel.get(item.name) || 0) + item.quantity);
      byCategory.set(category, (byCategory.get(category) || 0) + item.quantity);
      if (item.size) {
        const label = category + " · " + item.size;
        bySize.set(label, (bySize.get(label) || 0) + item.quantity);
      }
    }
  }

  const metrics = [
    ["Ventas verificadas", verified.length],
    ["Unidades vendidas", units],
    ["Total verificado", money(revenue)]
  ].map(([label, value]) => {
    const card = element("div", undefined, "metric-card");
    card.append(element("span", label), element("strong", value));
    return card;
  });
  byId("sales-metrics").replaceChildren(...metrics);

  const rankings = [
    ["Modelos más vendidos", byModel],
    ["Talles más vendidos", bySize]
  ].map(([title, counts]) => {
    const card = element("section", undefined, "metric-card ranking-card");
    card.append(element("h3", title));
    const top = Array.from(counts)
      .sort(([nameA, countA], [nameB, countB]) => countB - countA || nameA.localeCompare(nameB, "es"))
      .slice(0, 5);
    if (!top.length) {
      card.append(element("p", "Todavía sin datos."));
      return card;
    }
    const list = element("ol", undefined, "ranking");
    for (const [index, [name, count]] of top.entries()) {
      const row = element("li");
      row.append(element("span", name), element("strong", count + " u."));
      const track = element("span", undefined, "ranking-track");
      const bar = element("span", undefined, "ranking-bar");
      bar.style.backgroundColor = ["#00796f", "#638dc0", "#e0aa55", "#a383ac", "#87a597"][index];
      bar.setAttribute("aria-hidden", "true");
      bar.style.width = (100 * count / top[0][1]) + "%";
      track.append(bar);
      row.append(track);
      list.append(row);
    }
    card.append(list);
    return card;
  });
  byId("sales-rankings").replaceChildren(salesDistribution(byCategory, units), ...rankings);
  renderSalesReports(verified);
}

function renderSalesReports(verified) {
  const employeeTotals = new Map();
  const dailyTotals = new Map();
  for (const sale of verified) {
    for (const [totals, key] of [[employeeTotals, sale.seller || "Sin asignar"],
                                [dailyTotals, sale.sold_on || ""]]) {
      if (!totals.has(key)) totals.set(key, { count: 0, amount: 0 });
      const summary = totals.get(key);
      summary.count += 1;
      summary.amount += sale.total;
    }
  }

  const formatDate = new Intl.DateTimeFormat("es-AR", { dateStyle: "medium", timeZone: "UTC" });
  const rowsByEmployee = [...employeeTotals].sort(([nameA, a], [nameB, b]) =>
    b.count - a.count || b.amount - a.amount || nameA.localeCompare(nameB, "es"));
  const rowsByDate = [...dailyTotals].sort(([a], [b]) => b.localeCompare(a))
    .map(([date, summary]) => [date ? formatDate.format(new Date(date + "T00:00:00Z")) : "Sin fecha registrada", summary]);

  for (const [id, label, rows] of [
    ["employee-report", "Empleado", rowsByEmployee],
    ["daily-report", "Día de la venta", rowsByDate]
  ]) {
    const container = byId(id);
    if (!rows.length) {
      container.replaceChildren(element("p", "Todavía sin ventas verificadas."));
      continue;
    }
    const table = element("table", undefined, "report-table");
    const headings = table.createTHead().insertRow();
    for (const title of [label, "Ventas", "Importe"]) {
      const heading = element("th", title);
      heading.scope = "col";
      headings.append(heading);
    }
    const body = table.createTBody();
    for (const [name, summary] of rows) {
      const row = body.insertRow();
      const heading = element("th", name);
      heading.scope = "row";
      row.append(heading, element("td", summary.count), element("td", money(summary.amount)));
    }
    container.replaceChildren(table);
  }
}

function previewReceipt(sale, payment) {
  const dialog = byId("receipt-preview");
  const image = byId("receipt-image");
  const feedback = byId("receipt-feedback");
  byId("receipt-title").textContent = "Comprobante · Venta #" + sale.id;
  image.hidden = true;
  feedback.textContent = "Cargando comprobante…";
  image.onload = () => {
    feedback.textContent = "";
    image.hidden = false;
  };
  image.onerror = () => {
    feedback.textContent = "No se pudo cargar el comprobante. Cerrá y volvé a abrirlo para reintentar.";
  };
  image.src = "/api/ventas/" + sale.id + (payment ? "/pagos/" + payment.id : "") + "/comprobante";
  dialog.showModal();
}

function partialPaymentList(sale, update) {
  const list = element("div", undefined, "stack partial-payments");
  for (const [index, payment] of sale.payments.entries()) {
    const row = element("div", undefined, "stack partial-payment");
    const heading = element("div", undefined, "line");
    const state = {pending: "Por verificar", verified: "Verificado", rejected: "Rechazado"}[payment.status];
    heading.append(element("strong", "Pago " + (index + 1) + " · " + money(payment.amount)),
      element("span", state));
    row.append(heading);
    const buttons = element("div", undefined, "actions");
    const receipt = addIcon(action("Ver comprobante", () => previewReceipt(sale, payment), "secondary"), "receipt");
    receipt.setAttribute("aria-haspopup", "dialog");
    buttons.append(receipt);
    if (payment.status === "pending") {
      const form = element("form", undefined, "stack");
      const label = element("label", "Importe acreditado");
      const amount = element("input");
      amount.inputMode = "decimal";
      amount.required = true;
      amount.value = (payment.amount / 100).toFixed(2).replace(".", ",");
      label.append(amount);
      const verify = addIcon(element("button", "Verificar parcial"), "check");
      const reject = action("Rechazar comprobante", () =>
        update("pagos/" + payment.id + "/rechazar", reject, "Comprobante rechazado."), "secondary");
      buttons.append(verify, reject);
      form.append(label, buttons);
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        update("pagos/" + payment.id + "/verificar", verify, "Pago parcial verificado.", {amount: amount.value.trim()});
      });
      row.append(form);
    } else {
      row.append(buttons);
    }
    list.append(row);
  }
  return list;
}

function renderSaleCards(container, sales, showSeller, refresh) {
  const open = new Set([...container.querySelectorAll("details[open]")].map((details) =>
    details.closest(".sale-card").id));
  if (!container.dataset.snapshot && location.hash.startsWith("#sale-")) open.add(location.hash.slice(1));

  function cardFor(sale) {
    const card = element("article", undefined, "sale-card");
    card.id = "sale-" + sale.id;
    const heading = element("div", undefined, "sale-card-heading");
    const title = element("div");
    title.append(element("h3", "Venta #" + sale.id));
    if (!sale.items.length) title.append(element("small", "Cobro por importe"));
    if (showSeller) title.append(element("small", sale.seller || "Sin asignar"));
    heading.append(title, element("strong", money(sale.total), "sale-amount"));
    const states = element("div", undefined, "sale-states");
    states.append(
      addIcon(element("span", sale.verified ? "Pago verificado"
        : sale.received ? "Comprobante recibido" : "Esperando comprobante",
      "sale-state " + (sale.verified ? "state-done" : "state-wait")), sale.received ? "receipt" : "clock"),
      addIcon(element("span", sale.delivered ? "Entregada" : "Por entregar",
        "sale-state " + (sale.delivered ? "state-done" : "state-neutral")), sale.delivered ? "check" : "box")
    );
    card.append(heading, states);

    async function update(endpoint, button, message, data = {}) {
      button.disabled = true;
      try {
        await post("/api/ventas/" + sale.id + "/" + endpoint, data);
        await refresh();
        report(message);
      } catch (error) {
        report(error);
      } finally {
        button.disabled = false;
      }
    }

    const actions = element("div", undefined, "actions sale-card-actions");
    const receipt = action("Ver comprobante", () => previewReceipt(sale), "secondary");
    receipt.setAttribute("aria-haspopup", "dialog");
    if ((!sale.received && !sale.partial) || (sale.partial && !sale.verified)) {
      const qr = action("Mostrar QR", async () => {
        qr.disabled = true;
        try {
          showQr(await api("/api/ventas/" + sale.id + "/qr"));
        } catch (error) {
          report(error);
        } finally {
          qr.disabled = false;
        }
      });
      actions.append(addIcon(qr, "qr"));
    }
    if (sale.received && !sale.partial) {
      actions.append(addIcon(receipt, "receipt"));
      if (!sale.delivered) {
        const deliver = action("Entregar", () => update("entregar", deliver, "Entrega registrada. Stock actualizado."));
        actions.append(addIcon(deliver, "box"));
      }
      if (!sale.verified) {
        const verify = action("Verificar pago", () => update("verificar", verify, "Pago verificado."), "secondary");
        actions.append(addIcon(verify, "check"));
      }
    }
    if (sale.partial) {
      const balance = sale.total - sale.paid;
      const totals = element("div", undefined, "line");
      totals.append(element("span", "Verificado " + money(sale.paid)),
        element("strong", "Saldo " + money(balance)));
      card.append(totals, partialPaymentList(sale, update));
      if (sale.verified && !sale.delivered) {
        const deliver = action("Entregar", () => update("entregar", deliver, "Entrega registrada. Stock actualizado."));
        actions.append(addIcon(deliver, "box"));
      }
    }
    if (actions.childElementCount) card.append(actions);

    const details = element("details", undefined, "sale-card-details");
    details.open = open.has(card.id);
    const body = element("div", undefined, "stack sale-detail");
    const link = element("a", "Abrir página de la venta");
    link.href = new URL(sale.link).pathname;
    const buyerLink = element("a", "Enlace para el celular");
    buyerLink.href = sale.link;
    body.append(saleBreakdown(sale), link, buyerLink);
    if (!sale.verified && !sale.paid) {
      const confirmation = element("div", undefined, "stack sale-confirmation");
      confirmation.hidden = true;
      const cancel = action("Cancelar venta", () => {
        confirmation.hidden = false;
        keep.focus();
      }, "secondary cancel-sale");
      const keep = action("Conservar venta", () => {
        confirmation.hidden = true;
        cancel.focus();
      }, "secondary");
      const confirm = action("Confirmar cancelación",
        () => update("cancelar", confirm, "Venta #" + sale.id + " cancelada."), "secondary cancel-sale");
      const controls = element("div", undefined, "actions");
      controls.append(keep, confirm);
      confirmation.append(element("p", sale.delivered
        ? "La venta se cancelará y las unidades volverán al stock."
        : "La venta se cancelará y su QR dejará de funcionar."), controls);
      body.append(addIcon(cancel, "close"), confirmation);
    }
    details.append(addIcon(element("summary", "Detalle de la venta"), "down"), body);
    card.append(details);
    return card;
  }

  const priority = (sale) => sale.received ? Number(Boolean(sale.delivered)) : 2;
  const pending = sales.filter((sale) => !sale.verified || !sale.delivered)
    .sort((a, b) => priority(a) - priority(b) || b.id - a.id);
  const groups = [
    ["Para atender", pending],
    ["Completadas", sales.filter((sale) => sale.verified && sale.delivered)]
  ].filter(([, items]) => items.length);
  container.replaceChildren(...(groups.length ? groups.map(([name, items]) => {
    const section = element("section", undefined, "stack sale-group");
    const cards = element("div", undefined, "sale-grid");
    cards.append(...items.map(cardFor));
    section.append(element("h2", name), cards);
    return section;
  }) : [element("p", "Todavía no hay ventas.", "panel")]));
}

async function summaryPage() {
  const employee = byId("employee");
  const [products, usernames, sales] = await Promise.all([
    getProducts(), api("/api/empleados"), api("/api/ventas")
  ]);
  let latestSales = sales;
  let snapshot = JSON.stringify(sales);

  for (const username of usernames) {
    const option = element("option", username);
    option.value = username;
    employee.append(option);
  }

  function updateDashboard() {
    if (latestSales.some((sale) => !sale.seller) && !employee.querySelector('option[value="unassigned"]')) {
      const unassigned = element("option", "Sin asignar");
      unassigned.value = "unassigned";
      employee.append(unassigned);
    }
    const filtered = employee.value
      ? latestSales.filter((sale) => (sale.seller || "unassigned") === employee.value)
      : latestSales;
    renderDashboard(filtered, products);
  }
  employee.addEventListener("change", updateDashboard);
  updateDashboard();
  pollSales(async () => {
    const updated = await api("/api/ventas");
    const nextSnapshot = JSON.stringify(updated);
    if (nextSnapshot === snapshot) return;
    latestSales = updated;
    snapshot = nextSnapshot;
    updateDashboard();
  });
}

function pollSales(refresh) {
  async function poll() {
    try {
      await refresh();
    } catch (error) {
      report(error);
    } finally {
      setTimeout(poll, 3000);
    }
  }
  setTimeout(poll, 3000);
}

async function salesPage() {
  const container = byId("sales");
  async function refreshSales() {
    const sales = await api("/api/ventas");
    const qr = byId("qr");
    if (qr.dataset.saleId && !sales.some((sale) => String(sale.id) === qr.dataset.saleId)) {
      hideQr();
    }
    const snapshot = JSON.stringify(sales);
    if (snapshot !== container.dataset.snapshot) {
      renderSaleCards(container, sales, container.dataset.showSeller === "true", refreshSales);
      container.dataset.snapshot = snapshot;
    }
  }

  await refreshSales();
  pollSales(refreshSales);
  const focusedSale = document.getElementById(location.hash.slice(1));
  focusedSale?.scrollIntoView({ block: "nearest" });
}

async function registerPage() {
  let products = [];
  let creating = false;
  const cart = new Map();
  const selection = new Map();
  const search = byId("search");
  const create = addIcon(byId("create"), "qr");

  function change(id, amount) {
    const current = cart.get(id) || 0;
    const next = current + amount;
    const product = products.find((entry) => entry.id === id);
    if (next < 0 || (amount > 0 && next > Math.min(product.stock, 999))) return;
    if (next === 0) cart.delete(id);
    else cart.set(id, next);
    renderCart();
  }

  function renderCart() {
    const term = search.value.trim().toLocaleLowerCase("es");
    const entries = products.filter((product) => productName(product).toLocaleLowerCase("es").includes(term));
    renderProducts(byId("catalog"), entries, selection, "Agregar",
      (product) => change(product.id, 1),
      (product) => creating || (cart.get(product.id) || 0) >= Math.min(product.stock, 999),
      "No hay productos para mostrar.");
    let total = 0;
    const lines = Array.from(cart, ([id, quantity]) => {
      const product = products.find((entry) => entry.id === id);
      const row = element("div", undefined, "line");
      const remove = action("−", () => change(id, -1), "secondary");
      remove.setAttribute("aria-label", "Quitar una unidad de " + product.name);
      remove.disabled = creating;
      row.append(element("span", quantity + " × " + productName(product)),
        element("strong", money(quantity * product.unit)), remove);
      total += quantity * product.unit;
      return row;
    });
    byId("cart").replaceChildren(...(lines.length ? lines : [element("p", "Agregá productos para cobrar.")]));
    byId("total").textContent = money(total);
    create.disabled = creating || cart.size === 0;
  }

  search.addEventListener("input", renderCart);
  create.addEventListener("click", async () => {
    creating = true;
    renderCart();
    try {
      const sale = await post("/api/ventas", {
        items: Array.from(cart, ([id, quantity]) => ({ id, quantity })),
        partial: byId("cart-partial").checked
      });
      showQr(sale);
      cart.clear();
      report("QR generado para la venta #" + sale.id + ".");
    } catch (error) {
      report(error);
      getProducts().then((latest) => { products = latest; renderCart(); }).catch(report);
    } finally {
      creating = false;
      renderCart();
    }
  });

  const amountForm = byId("amount-sale");
  const amountButton = addIcon(amountForm.querySelector("button"), "qr");
  amountForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (creating) return;
    creating = true;
    amountButton.disabled = true;
    create.disabled = true;
    try {
      const fields = new FormData(amountForm);
      const sale = await post("/api/ventas", {
        amount: fields.get("amount").trim(),
        partial: fields.has("partial")
      });
      amountForm.reset();
      showQr(sale);
      report("QR generado para la venta #" + sale.id + ".");
    } catch (error) {
      report(error);
    } finally {
      creating = false;
      amountButton.disabled = false;
      renderCart();
    }
  });

  products = await getProducts();
  renderCart();
  const qr = byId("qr");
  setInterval(async () => {
    if (!qr.dataset.saleId) return;
    const id = qr.dataset.saleId;
    try {
      const sales = await api("/api/ventas");
      if (qr.dataset.saleId !== id) return;
      const sale = sales.find((entry) => String(entry.id) === id);
      if (!sale) hideQr();
      else setQrStatus(sale.received);
    } catch (error) {
      report(error);
    }
  }, 3000);
}

if (page === "register") registerPage().catch(report);
if (page === "sales") salesPage().catch(report);
if (page === "summary") summaryPage().catch(report);
if (page === "stock") stockPage().catch(report);

const goBack = byId("go-back");
if (goBack) {
  goBack.addEventListener("click", () => {
    if (history.length > 1) {
      history.back();
    } else {
      byId("back-message").textContent = "Podés cerrar esta pestaña para salir de la venta.";
    }
  });
}

for (const button of document.querySelectorAll("[data-copy]")) {
  button.addEventListener("click", async () => {
    const status = byId("transfer-copy-status");
    try {
      await navigator.clipboard.writeText(button.dataset.copy);
      status.textContent = "Copiado.";
    } catch {
      status.textContent = "Seleccioná y copiá el dato manualmente.";
    }
  });
}
