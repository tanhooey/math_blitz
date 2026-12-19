export type ApiEnvelope<T> = {
    status: string
    data: T | null
    error: string | null
}

const API_BASE = "https://localhost:8000"

export async function apiRequest<T>(
    path: string,
    options: RequestInit = {},
): Promise<T> {
    const response = await fetch(`${API_BASE}${path}`, {
        credentials: "include",
        ...options,
        headers: {
            ...(options.body ? { "Content-Type": "application/json" } : {}),
            ...options.headers,
        },
    })

    let envelope: ApiEnvelope<T> | null = null
    try {
        envelope = await response.json() as ApiEnvelope<T>
    } catch {
        throw new Error("The server returned an unreadable response.")
    }

    if (!response.ok || envelope.status !== "success") {
        throw new Error(envelope.error || `Request failed (${response.status}).`)
    }

    return envelope.data as T
}
