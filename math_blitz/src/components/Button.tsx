export default function Button({
    name,
    type = "button",
    onClick,
    disabled = false,
}: {
    name: string
    type?: "button" | "submit" | "reset"
    onClick?: () => void
    disabled?: boolean
}) {

    return <>
        <button
            type={type}
            onClick={onClick}
            disabled={disabled}
            className="bg-blue-500 m-2 hover:bg-blue-400 text-white font-bold py-2 px-4 border-b-4 border-blue-700 hover:border-blue-500 rounded disabled:opacity-50 disabled:cursor-not-allowed"
        >
            {name}
        </button>
    </>
}
