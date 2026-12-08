// Send-money page. Talks only to the Wiremit API on this same origin.
// Money math stays in integer cents so the preview matches app/fee.py:
// 3% rounded half up to the nearest cent, then raised to 2.00 USD if lower.

const MIN_CENTS = 1000;
const MAX_CENTS = 100000;
const MIN_FEE_CENTS = 200;

const STATUS_LABEL = {
  PENDING: "Pending",
  PAID: "Paid",
  FAILED: "Failed",
  CANCELLED: "Cancelled",
};

const state = {
  customers: [],
  customerId: null,
  recipients: [],
  transfers: [],
  statusFilter: "ALL",
  loadToken: 0,
};

const customerSelect = document.querySelector("#customer");
const customerMeta = document.querySelector("#customer-meta");
const recipientSelect = document.querySelector("#recipient");
const recipientNote = document.querySelector("#recipient-note");
const amountInput = document.querySelector("#amount");
const feePreview = document.querySelector("#fee-preview");
const totalPreview = document.querySelector("#total-preview");
const previewNote = document.querySelector("#preview-note");
const sendButton = document.querySelector("#send-button");
const sendForm = document.querySelector("#send-form");
const formMessage = document.querySelector("#form-message");
const historySection = document.querySelector("#history");
const historyMessage = document.querySelector("#history-message");
const tableWrap = document.querySelector("#table-wrap");
const transferRows = document.querySelector("#transfer-rows");
const emptyHistory = document.querySelector("#empty-history");
const appAlert = document.querySelector("#app-alert");
const filterGroup = document.querySelector(".filters");

customerSelect.addEventListener("change", () => {
  if (!customerSelect.value) {
    return;
  }
  state.statusFilter = "ALL";
  for (const item of filterGroup.querySelectorAll("button")) {
    item.setAttribute("aria-pressed", item.dataset.status === "ALL" ? "true" : "false");
  }
  loadCustomer(customerSelect.value);
});

amountInput.addEventListener("input", () => {
  setMessage(formMessage, "");
  updatePreview();
});

recipientSelect.addEventListener("change", () => {
  setMessage(formMessage, "");
});

sendForm.addEventListener("submit", submitTransfer);

filterGroup.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-status]");
  if (!button || !state.customerId) {
    return;
  }
  state.statusFilter = button.dataset.status;
  for (const item of filterGroup.querySelectorAll("button")) {
    item.setAttribute("aria-pressed", item === button ? "true" : "false");
  }
  loadCustomer(state.customerId, { keepFormMessage: true });
});

transferRows.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-cancel]");
  if (!button) {
    return;
  }
  cancelTransfer(button.dataset.cancel, button);
});

updatePreview();
loadCustomers();

function centsToText(cents) {
  const whole = Math.floor(cents / 100);
  const fraction = String(cents % 100).padStart(2, "0");
  return `${whole}.${fraction}`;
}

// Same rule as calculate_fee: round 3% half up, then apply the 2.00 minimum.
function previewQuote(raw) {
  const text = raw.trim();
  if (text === "" || /^\d+\.$/.test(text)) {
    return { state: "empty" };
  }
  if (/^\d+\.\d{3,}$/.test(text)) {
    return { state: "invalid", message: "amount must have at most 2 decimal places" };
  }
  if (!/^\d+(\.\d{1,2})?$/.test(text)) {
    return { state: "invalid", message: "amount must be a number or a decimal string" };
  }

  const [whole, fraction = ""] = text.split(".");
  const cents = Number(whole) * 100 + Number((fraction + "00").slice(0, 2));
  if (cents < MIN_CENTS || cents > MAX_CENTS) {
    return {
      state: "invalid",
      message: "amount must be between 10.00 and 1000.00 USD inclusive",
    };
  }

  const percentage = Math.floor((cents * 3 + 50) / 100);
  const fee = Math.max(percentage, MIN_FEE_CENTS);
  return {
    state: "ok",
    amount: centsToText(cents),
    fee: centsToText(fee),
    total: centsToText(cents + fee),
  };
}

function updatePreview() {
  const quote = previewQuote(amountInput.value);
  amountInput.removeAttribute("aria-invalid");
  previewNote.classList.remove("is-invalid");

  if (quote.state === "empty") {
    feePreview.textContent = "—";
    totalPreview.textContent = "—";
    previewNote.textContent = "Enter an amount between 10.00 and 1,000.00 USD.";
    return;
  }
  if (quote.state === "invalid") {
    feePreview.textContent = "—";
    totalPreview.textContent = "—";
    previewNote.textContent = quote.message;
    previewNote.classList.add("is-invalid");
    amountInput.setAttribute("aria-invalid", "true");
    return;
  }

  feePreview.textContent = `${quote.fee} USD`;
  totalPreview.textContent = `${quote.total} USD`;
  previewNote.textContent = "3% rounded half up to cents, with a 2.00 USD minimum.";
}

async function loadCustomers() {
  try {
    state.customers = await fetchJson("/customers");
  } catch (error) {
    showBanner(error.message);
    customerSelect.innerHTML = "";
    customerSelect.append(option("", "Could not load customers"));
    customerSelect.disabled = true;
    sendButton.disabled = true;
    return;
  }

  customerSelect.innerHTML = "";
  if (state.customers.length === 0) {
    customerSelect.append(option("", "No customers yet"));
    customerSelect.disabled = true;
    sendButton.disabled = true;
    showBanner("No customers are in the database yet.");
    return;
  }

  for (const customer of state.customers) {
    customerSelect.append(option(String(customer.id), customer.fullName));
  }
  await loadCustomer(state.customers[0].id);
}

async function loadCustomer(customerId, { keepFormMessage = false } = {}) {
  const token = ++state.loadToken;
  state.customerId = String(customerId);
  customerSelect.value = state.customerId;
  if (!keepFormMessage) {
    setMessage(formMessage, "");
  }
  setMessage(historyMessage, "");
  historySection.setAttribute("aria-busy", "true");

  const transferUrl = new URL(
    `/customers/${customerId}/transfers`,
    window.location.origin,
  );
  if (state.statusFilter !== "ALL") {
    transferUrl.searchParams.set("status", state.statusFilter);
  }

  try {
    const [recipients, transfers] = await Promise.all([
      fetchJson(`/customers/${customerId}/recipients`),
      fetchJson(`${transferUrl.pathname}${transferUrl.search}`),
    ]);
    if (token !== state.loadToken) {
      return;
    }
    state.recipients = recipients;
    state.transfers = transfers;
    renderCustomer();
    renderRecipients();
    renderTransfers();
  } catch (error) {
    if (token !== state.loadToken) {
      return;
    }
    setMessage(historyMessage, error.message, "error");
    emptyHistory.hidden = false;
    emptyHistory.textContent = "Transfers could not be loaded.";
    tableWrap.hidden = true;
  } finally {
    if (token === state.loadToken) {
      historySection.setAttribute("aria-busy", "false");
    }
  }
}

function renderCustomer() {
  const customer = state.customers.find(
    (item) => String(item.id) === state.customerId,
  );
  customerMeta.textContent = customer
    ? `${customer.email} · ${customer.phone}`
    : "";
}

function renderRecipients() {
  const previous = recipientSelect.value;
  recipientSelect.innerHTML = "";
  if (state.recipients.length === 0) {
    recipientSelect.append(option("", "No saved recipients"));
    recipientSelect.disabled = true;
    sendButton.disabled = true;
    recipientNote.textContent = "This customer has no saved recipients.";
    return;
  }

  recipientSelect.disabled = false;
  sendButton.disabled = false;
  recipientNote.textContent = "";
  for (const recipient of state.recipients) {
    const label = `${recipient.fullName} · ${recipient.bankOrWallet} · ${recipient.accountNumber}`;
    recipientSelect.append(option(String(recipient.id), label));
  }
  if ([...recipientSelect.options].some((item) => item.value === previous)) {
    recipientSelect.value = previous;
  }
}

function renderTransfers() {
  transferRows.innerHTML = "";
  const rows = state.transfers;
  const hasRows = rows.length > 0;
  tableWrap.hidden = !hasRows;
  emptyHistory.hidden = hasRows;
  if (!hasRows) {
    emptyHistory.textContent = state.statusFilter === "ALL"
      ? "This customer has not sent a transfer yet."
      : `No ${STATUS_LABEL[state.statusFilter].toLowerCase()} transfers.`;
    return;
  }

  const names = new Map(
    state.recipients.map((recipient) => [recipient.id, recipient]),
  );
  for (const transfer of rows) {
    const recipient = names.get(transfer.recipientId);
    const name = recipient ? recipient.fullName : `Recipient ${transfer.recipientId}`;
    const detail = recipient
      ? `${recipient.bankOrWallet} · ${recipient.accountNumber}`
      : "";

    const who = h("div", { class: "who" }, [
      h("span", {}, [name]),
      detail ? h("small", {}, [detail]) : "",
    ]);
    const when = h("time", { datetime: transfer.createdAt }, [
      formatWhen(transfer.createdAt),
    ]);
    const badge = h(
      "span",
      { class: `badge badge-${transfer.status.toLowerCase()}` },
      [STATUS_LABEL[transfer.status] || transfer.status],
    );

    const action = h("td", {}, []);
    if (transfer.status === "PENDING") {
      action.append(
        h("button", {
          type: "button",
          class: "button-quiet",
          "data-cancel": String(transfer.id),
          "aria-label": `Cancel pending transfer ${transfer.id} to ${name}`,
        }, ["Cancel"]),
      );
    }

    transferRows.append(
      h("tr", {}, [
        h("td", {}, [who]),
        h("td", { class: "num" }, [transfer.amount]),
        h("td", { class: "num" }, [transfer.fee]),
        h("td", { class: "num" }, [transfer.total]),
        h("td", {}, [when]),
        h("td", {}, [badge]),
        action,
      ]),
    );
  }
}

async function submitTransfer(event) {
  event.preventDefault();
  setMessage(formMessage, "");

  if (!recipientSelect.value) {
    setMessage(formMessage, "Choose a recipient before sending.", "error");
    return;
  }

  sendButton.disabled = true;
  sendButton.textContent = "Sending…";
  const recipient = state.recipients.find(
    (item) => String(item.id) === recipientSelect.value,
  );

  try {
    const transfer = await fetchJson("/transfers", {
      method: "POST",
      body: JSON.stringify({
        customerId: Number(state.customerId),
        recipientId: Number(recipientSelect.value),
        amount: amountInput.value.trim(),
      }),
    });
    const name = recipient ? recipient.fullName : "the recipient";
    setMessage(
      formMessage,
      `Sent ${transfer.amount} USD to ${name}. Fee ${transfer.fee} USD, total ${transfer.total} USD. Status ${transfer.status}.`,
      "success",
    );
    amountInput.value = "";
    updatePreview();
    await loadCustomer(state.customerId, { keepFormMessage: true });
  } catch (error) {
    setMessage(formMessage, error.message, "error");
  } finally {
    sendButton.disabled = state.recipients.length === 0;
    sendButton.textContent = "Send money";
  }
}

async function cancelTransfer(transferId, button) {
  button.disabled = true;
  button.textContent = "Cancelling…";
  setMessage(historyMessage, "");
  try {
    const transfer = await fetchJson(`/transfers/${transferId}/cancel`, {
      method: "PATCH",
    });
    await loadCustomer(state.customerId, { keepFormMessage: true });
    setMessage(
      historyMessage,
      `Transfer ${transfer.id} is now ${transfer.status}.`,
      "success",
    );
  } catch (error) {
    button.disabled = false;
    button.textContent = "Cancel";
    setMessage(historyMessage, error.message, "error");
  }
}

async function fetchJson(url, options = {}) {
  const headers = { Accept: "application/json" };
  if (options.body) {
    headers["Content-Type"] = "application/json";
  }
  let response;
  try {
    response = await fetch(url, { ...options, headers });
  } catch {
    throw new Error("Cannot reach the Wiremit API. Is the server running?");
  }
  if (!response.ok) {
    throw new Error(await errorDetail(response));
  }
  return response.json();
}

async function errorDetail(response) {
  try {
    const body = await response.json();
    if (typeof body.detail === "string" && body.detail) {
      return body.detail;
    }
  } catch {
    // The body was not JSON. Fall through to a status line.
  }
  return `Request failed (${response.status}).`;
}

function formatWhen(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Africa/Harare",
  }).format(date);
}

function setMessage(node, text, kind) {
  node.textContent = text;
  node.classList.remove("message-success", "message-error");
  if (kind) {
    node.classList.add(kind === "error" ? "message-error" : "message-success");
  }
}

function showBanner(text) {
  appAlert.hidden = false;
  appAlert.textContent = text;
}

function option(value, label) {
  const node = document.createElement("option");
  node.value = value;
  node.textContent = label;
  return node;
}

function h(tag, attrs, children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (key === "class") {
      node.className = value;
    } else {
      node.setAttribute(key, value);
    }
  }
  for (const child of children || []) {
    if (child === "" || child === null || child === undefined) {
      continue;
    }
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}
