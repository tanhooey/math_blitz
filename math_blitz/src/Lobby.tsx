import { Link, useParams } from "react-router"

export default function Lobby() {
    const { gameId } = useParams()

    return (
        <>
            <h1>MathBlitz</h1>
            <p>Lobby code: {gameId}</p>
            <p>Waiting for players. Real-time lobby sync arrives in a later phase.</p>
            <Link to="/">Back to home</Link>
        </>
    )
}
