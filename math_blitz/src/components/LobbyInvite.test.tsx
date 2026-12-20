import { cleanup, fireEvent, render, screen } from "@testing-library/react"
import { afterEach, expect, it, vi } from "vitest"
import LobbyInvite from "./LobbyInvite.tsx"

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it("copies a case-sensitive code or invite link and supports native sharing", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  const share = vi.fn().mockResolvedValue(undefined)
  vi.stubGlobal("navigator", { clipboard: { writeText }, share })
  render(<LobbyInvite gameId="aZ93" />)
  fireEvent.click(screen.getByText("Copy code"))
  expect(await screen.findByText("Code copied.")).toBeVisible()
  expect(writeText).toHaveBeenCalledWith("aZ93")
  fireEvent.click(screen.getByText("Copy invite link"))
  const url = `${window.location.origin}/?game=aZ93`
  expect(await screen.findByText("Invite link copied.")).toBeVisible()
  expect(writeText).toHaveBeenCalledWith(url)
  fireEvent.click(screen.getByText("Share"))
  expect(share).toHaveBeenCalledWith(expect.objectContaining({ url, text: expect.stringContaining("aZ93") }))
})

it("offers manual copying if the clipboard is unavailable", async () => {
  vi.stubGlobal("navigator", {})
  render(<LobbyInvite gameId="aZ93" />)
  fireEvent.click(screen.getByText("Copy invite link"))
  expect(await screen.findByLabelText("Invite link")).toHaveValue(`${window.location.origin}/?game=aZ93`)
})
