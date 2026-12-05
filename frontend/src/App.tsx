import { FormEvent, useEffect, useState } from "react";

type DocumentItem = {
  id: string;
  filename: string;
  status: string;
  pages_done: number;
  page_count: number | null;
};

type InvoiceItem = {
  id: string;
  invoice_number: string | null;
  supplier_name: string | null;
  total: string | null;
  review_status: string;
};

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init);
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

export default function App() {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [query, setQuery] = useState("");
  const [searchResults, setSearchResults] = useState<any[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [invoices, setInvoices] = useState<InvoiceItem[]>([]);
  const [error, setError] = useState("");

  const refresh = async () => {
    try {
      const data = await api<{ items: DocumentItem[] }>("/documents?limit=100");
      setDocuments(data.items);
    } catch (exc) {
      setError(String(exc));
    }
  };

  useEffect(() => {
    void refresh();
  }, []);

  useEffect(() => {
    if (!selected) {
      setInvoices([]);
      return;
    }
    void api<InvoiceItem[]>(`/documents/${selected}/invoices`)
      .then(setInvoices)
      .catch((exc) => setError(String(exc)));
  }, [selected]);

  const upload = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const input = form.elements.namedItem("files") as HTMLInputElement;
    if (!input.files?.length) return;
    const body = new FormData();
    Array.from(input.files).forEach((file) => body.append("files", file));
    try {
      await api("/documents", { method: "POST", body });
      form.reset();
      await refresh();
    } catch (exc) {
      setError(String(exc));
    }
  };

  const search = async (event: FormEvent) => {
    event.preventDefault();
    try {
      const data = await api<{ items: any[] }>(`/search?q=${encodeURIComponent(query)}&limit=100`);
      setSearchResults(data.items);
    } catch (exc) {
      setError(String(exc));
    }
  };

  const correct = async (invoiceId: string, field: string, value: string) => {
    try {
      await api(`/invoices/${invoiceId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ [field]: value || null }),
      });
      if (selected) {
        const updated = await api<InvoiceItem[]>(`/documents/${selected}/invoices`);
        setInvoices(updated);
      }
    } catch (exc) {
      setError(String(exc));
    }
  };

  return (
    <main>
      <h1>Document Intelligence</h1>
      {error && <p className="error">{error}</p>}
      <section>
        <h2>Upload</h2>
        <form onSubmit={upload}>
          <input name="files" type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff,.xlsx,.xls,.csv" />
          <button type="submit">Upload</button>
        </form>
      </section>
      <section>
        <h2>Documents</h2>
        <button onClick={() => void refresh()}>Refresh</button>
        <table>
          <thead><tr><th>Filename</th><th>Status</th><th>Pages</th></tr></thead>
          <tbody>
            {documents.map((item) => (
              <tr key={item.id} onClick={() => setSelected(item.id)}>
                <td>{item.filename}</td><td>{item.status}</td>
                <td>{item.pages_done}/{item.page_count ?? "?"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {selected && (
        <section>
          <h2>Invoices</h2>
          {invoices.map((invoice) => (
            <div className="invoice" key={invoice.id}>
              <span>{invoice.invoice_number ?? "No number"} - {invoice.supplier_name ?? "Unknown supplier"} - {invoice.total ?? "No total"}</span>
              <label>Supplier <input defaultValue={invoice.supplier_name ?? ""} onBlur={(event) => void correct(invoice.id, "supplier_name", event.target.value)} /></label>
              <label>Total <input defaultValue={invoice.total ?? ""} onBlur={(event) => void correct(invoice.id, "total", event.target.value)} /></label>
              <b>{invoice.review_status}</b>
            </div>
          ))}
        </section>
      )}
      <section>
        <h2>Search</h2>
        <form onSubmit={search}>
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search documents" />
          <button type="submit">Search</button>
        </form>
        {searchResults.map((item) => (
          <article key={`${item.document_id}-${item.page_no}`}>
            <strong>{item.filename} page {item.page_no}</strong>
            <p>{item.text}</p>
          </article>
        ))}
      </section>
    </main>
  );
}
