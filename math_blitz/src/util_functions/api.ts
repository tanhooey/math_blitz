export type ApiEnvelope<T> = {
    status: string
    data: T | null
    error: string | null
}

function configuredBase(value: string | undefined): string | null {
    if (typeof value !== "string") {
        return null
    }
    const trimmed = value.trim()
    return trimmed ? trimmed.replace(/\/$/, "") : null
}

export function resolveApiBase(): string {
    const configured = configuredBase(import.meta.env.VITE_API_BASE)
    if (configured !== null) {
        return configured
    }
    if (import.meta.env.DEV) {
        return "https://localhost:8000"
    }
    return ""
}

const API_BASE = resolveApiBase()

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
