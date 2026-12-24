// Every request to our API goes through here, so errors look the same everywhere.

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status; // 0 means we never reached the server
  }
}

export async function api(path, { body, token } = {}) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method: body ? "POST" : "GET",
      headers: {
        ...(body && { "Content-Type": "application/json" }),
        ...(token && { Authorization: `Bearer ${token}` }),
      },
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const readable = typeof data?.detail === "string" ? data.detail : "Something went wrong. Please try again.";
    throw new ApiError(response.status, readable);
  }
  return data;
}
