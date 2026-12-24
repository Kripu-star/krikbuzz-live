import { useEffect, useRef, useState } from "react";

/** Log in or sign up. <dialog> gives us Escape to close and keeps keyboard focus inside. */
export default function AuthDialog({ open, onClose, auth }) {
  const dialog = useRef(null);
  const [isNew, setIsNew] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) dialog.current.showModal();
    else dialog.current.close();
  }, [open]);

  async function submit(event) {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.target));
    setBusy(true);
    setError("");
    try {
      await (isNew ? auth.signUp(fields) : auth.logIn(fields));
      event.target.reset();
      onClose();
    } catch (problem) {
      setError(problem.status === 422 ? "Check your details: one of them isn't valid." : problem.message);
    } finally {
      setBusy(false);
    }
  }

  function switchMode() {
    setIsNew(!isNew);
    setError("");
  }

  return (
    <dialog ref={dialog} onClose={onClose} aria-labelledby="auth-title">
      <form onSubmit={submit}>
        <h2 id="auth-title">{isNew ? "Create your account" : "Log in"}</h2>
        {isNew && (
          <label>
            Name
            <input name="name" autoComplete="name" required maxLength={50} />
          </label>
        )}
        <label>
          Email
          <input name="email" type="email" autoComplete="email" required />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            autoComplete={isNew ? "new-password" : "current-password"}
            required
            minLength={isNew ? 8 : undefined}
            aria-describedby={isNew ? "password-hint" : undefined}
          />
          {isNew && <small id="password-hint">At least 8 characters</small>}
        </label>
        <p className="form-error" role="alert">{error}</p>
        <button className="primary" disabled={busy}>
          {busy ? "One moment…" : isNew ? "Create account" : "Log in"}
        </button>
        <button type="button" className="link" onClick={switchMode}>
          {isNew ? "I already have an account" : "Create a new account"}
        </button>
        <button type="button" className="close" aria-label="Close" onClick={onClose}>✕</button>
      </form>
    </dialog>
  );
}
