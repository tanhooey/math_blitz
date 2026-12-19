import { useState } from 'react'
import type { FormEvent } from 'react'
type PRELOBBY_STATES = "default" | "find_game" | "join_game" | "create_game"
import Button from './Button'
import { useNavigate } from 'react-router'
import TextInput from './TextInput'
import { apiRequest } from '../util_functions/api.ts'
import type { Difficulty, WinMode } from '../util_functions/lobby_protocol.ts'

type GameIdData = {
    game_id: string
}

export default function PreLobbyComponent() {
    const [prelobby_state, set_prelobby_state] = useState<PRELOBBY_STATES>("default")
    const [error_message, set_error_message] = useState<string | null>(null)
    const [winMode, setWinMode] = useState<WinMode>("target_score")
    const [targetScore, setTargetScore] = useState(15)
    const [timeLimitSeconds, setTimeLimitSeconds] = useState(60)
    const [difficulty, setDifficulty] = useState<Difficulty>("medium")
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
                    win_mode: winMode,
                    target_score: targetScore,
                    time_limit_seconds: timeLimitSeconds,
                    difficulty,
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
                    <div>
                        <label className="m-2" htmlFor="win_mode">Win mode</label>
                        <select
                            id="win_mode"
                            className="p-1 border border-black"
                            value={winMode}
                            onChange={(event) => setWinMode(event.target.value as WinMode)}
                        >
                            <option value="target_score">Target score</option>
                            <option value="timer">Timer</option>
                        </select>
                    </div>
                    {winMode === "target_score" ? (
                        <div>
                            <label className="m-2" htmlFor="target_score">Target score</label>
                            <select
                                id="target_score"
                                className="p-1 border border-black"
                                value={targetScore}
                                onChange={(event) => setTargetScore(Number(event.target.value))}
                            >
                                <option value={15}>15 points</option>
                                <option value={30}>30 points</option>
                            </select>
                        </div>
                    ) : (
                        <div>
                            <label className="m-2" htmlFor="time_limit_seconds">Time limit</label>
                            <select
                                id="time_limit_seconds"
                                className="p-1 border border-black"
                                value={timeLimitSeconds}
                                onChange={(event) => setTimeLimitSeconds(Number(event.target.value))}
                            >
                                <option value={60}>60 seconds</option>
                                <option value={120}>120 seconds</option>
                            </select>
                        </div>
                    )}
                    <div>
                        <label className="m-2" htmlFor="difficulty">Difficulty</label>
                        <select
                            id="difficulty"
                            className="p-1 border border-black"
                            value={difficulty}
                            onChange={(event) => setDifficulty(event.target.value as Difficulty)}
                        >
                            <option value="easy">Easy</option>
                            <option value="medium">Medium</option>
                            <option value="hard">Hard</option>
                        </select>
                    </div>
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
