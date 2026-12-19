import { useState } from 'react'
import type { FormEvent } from 'react'
type PRELOBBY_STATES = "default" | "find_game" | "join_game" | "create_game"
import Button from './Button'
import { useNavigate } from 'react-router'
import TextInput from './TextInput'
import { apiRequest } from '../util_functions/api.ts'

type GameIdData = {
    game_id: string
}

export default function PreLobbyComponent() {
    const [prelobby_state, set_prelobby_state] = useState<PRELOBBY_STATES>("default")
    const [error_message, set_error_message] = useState<string | null>(null)
    const navigate = useNavigate()

    const handleJoinGame = async (e: FormEvent<HTMLFormElement>) => {
        e.preventDefault();
        set_error_message(null)
        const formData = new FormData(e.currentTarget);
        const lobbyCode = formData.get("Lobby_Code") as string;
        const playerName = formData.get("Name") as string;

        try {
            const data = await apiRequest<GameIdData>("/api/join_game", {
                method: "POST",
                body: JSON.stringify({
                    player_name: playerName,
                    game_id: lobbyCode
                })
            })
            navigate(`/${data.game_id}`)
        } catch (error) {
            set_error_message(error instanceof Error ? error.message : "Failed to join the game.")
        }
    };

    const handleCreateGame = async (e: FormEvent<HTMLFormElement>) => {
        e.preventDefault();
        set_error_message(null)
        const formData = new FormData(e.currentTarget);
        const playerName = formData.get("Name") as string;

        try {
            const data = await apiRequest<GameIdData>("/api/create_game", {
                method: "POST",
                body: JSON.stringify({
                    player_name: playerName,
                })
            })
            navigate(`/${data.game_id}`)
        } catch (error) {
            set_error_message(error instanceof Error ? error.message : "Failed to create the game.")
        }
    };

    switch (prelobby_state) {
        case "default":
            return <>
                <Button name={"Join Game"}
                    onClick={() => set_prelobby_state("find_game")} />
                <Button name={"Create Game"}
                    onClick={() => set_prelobby_state("create_game")} />
            </>
        case "find_game":
            return <>
                {error_message && <p role="alert">{error_message}</p>}
                <form onSubmit={handleJoinGame}>
                    <TextInput fieldLabel={"Name"} />
                    <TextInput fieldLabel={"Lobby Code"} />
                    <Button
                        name={"Back"}
                        onClick={() => {
                            navigate("/")
                            set_prelobby_state("default")
                            set_error_message(null)
                        }
                        } />
                    <Button
                        name={"Join"}
                        type={"submit"}
                    />
                </form>
            </>
        case "create_game":
            return <>
                {error_message && <p role="alert">{error_message}</p>}
                <form onSubmit={handleCreateGame}>
                    <TextInput fieldLabel={"Name"} />
                    <Button
                        name={"Back"}
                        onClick={() => {
                            navigate("/")
                            set_prelobby_state("default")
                            set_error_message(null)
                        }
                        } />
                    <Button
                        name={"Create"}
                        type={"submit"}
                    />
                </form>
            </>
        default:
            return <></>
    }
}
