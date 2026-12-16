import { useState, type FormEvent } from "react";
import { ApiError, sendAdminRequest } from "../api";
import { useSession } from "../App";
import { buttonClass, inputClass } from "./Connection";

const CATEGORIES = [
  { value: "role", label: "Role change" },
  { value: "user_type", label: "User type change" },
  { value: "items", label: "Item ownership" },
  { value: "groups", label: "Group ownership" },
  { value: "extensions", label: "Extensions / licenses" },
  { value: "other", label: "Other request" },
];

export function RequestPage() {
  const { session } = useSession();
  const [category, setCategory] = useState("other");
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [email, setEmail] = useState(session.email || "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError("");
    setNotice("");
    try {
      const result = await sendAdminRequest({ category, subject, message, email });
      setNotice(result.message || "Request sent.");
      setSubject("");
      setMessage("");
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not send the request.");
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="panel">
      <h2 className="text-xl font-semibold">Request to administrator</h2>
      <p className="mt-2 text-slate-500">
        Describe what you need. The form is emailed to the workspace administrator.
      </p>
      {!session.admin_email_configured && (
        <p role="alert" className="mt-4 rounded-md bg-amber-50 px-3 py-2 text-amber-900">
          Admin email is not configured yet. Set ADMIN_EMAIL and SMTP_* in .env.
        </p>
      )}
      {notice && <p role="status" className="mt-4 rounded-md bg-green-50 px-3 py-2 text-green-800">{notice}</p>}
      {error && <p role="alert" className="mt-4 rounded-md bg-red-50 px-3 py-2 text-red-800">{error}</p>}
      <form onSubmit={onSubmit} className="mt-4 grid max-w-xl gap-3">
        <label className="grid gap-1 text-sm font-semibold">
          Category
          <select value={category} onChange={(event) => setCategory(event.target.value)} className={inputClass}>
            {CATEGORIES.map((item) => (
              <option key={item.value} value={item.value}>{item.label}</option>
            ))}
          </select>
        </label>
        <label className="grid gap-1 text-sm font-semibold">
          Subject
          <input
            required
            value={subject}
            maxLength={200}
            onChange={(event) => setSubject(event.target.value)}
            className={inputClass}
            placeholder="Short summary"
          />
        </label>
        <label className="grid gap-1 text-sm font-semibold">
          Message
          <textarea
            required
            value={message}
            maxLength={5000}
            rows={8}
            onChange={(event) => setMessage(event.target.value)}
            className={inputClass}
            placeholder="What should the administrator do?"
          />
        </label>
        <label className="grid gap-1 text-sm font-semibold">
          Your email (optional reply-to)
          <input
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className={inputClass}
            placeholder="name@example.com"
          />
        </label>
        <p className="text-sm text-slate-500">
          Sending as {session.full_name || session.account} ({session.account}).
        </p>
        <button type="submit" disabled={pending || !session.admin_email_configured} className={buttonClass}>
          {pending ? "Sending…" : "Send request"}
        </button>
      </form>
    </section>
  );
}
