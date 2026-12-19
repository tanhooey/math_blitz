import { apiRequest } from "./api.ts"

const setSessionCookie = async () => {
    await apiRequest<null>("/api/start_session")
    return null
}
export default setSessionCookie
