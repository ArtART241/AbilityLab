#pragma once

#include "CoreMinimal.h"
#include "Interfaces/IHttpRequest.h"

/** One finished call. The same numbers as harness/backends/base.py's Completion. */
struct FSpellLlmResult
{
	bool bOk = false;
	/** What went wrong with the call itself; a bad program is the validator's business. */
	FString Error;
	FString Text;
	FString FinishReason;
	double TotalSeconds = 0.0;
	/** Until the first bytes arrived. Measured at the game's HTTP tick, so a rough value. */
	double FirstBytesSeconds = 0.0;
	int32 PromptTokens = 0;
	int32 CachedTokens = 0;
	int32 OutputTokens = 0;
	double TokensPerSecond = 0.0;
	int32 ReasoningChars = 0;
	/** The model file the server answered with, and its build: every streamed chunk names them. */
	FString Model;
	FString ServerBuild;
};

/**
 *  Asks llama-server for a spell, without blocking the game: Unreal's HTTP module works on its own
 *  thread and calls back on the game thread. The request is the one
 *  harness/backends/llama_server.py sends in constrained mode (spec §2): the fixed prompt first,
 *  the player's text last, our grammar without whitespace (spell.gbnf), streaming on, prompt cache on.
 *
 *  The server is a separate process (spec §2), in the editor and in the packaged game alike.
 *  Address: http://127.0.0.1:8080, or -SpellLlmUrl=<address> on the command line.
 *
 *  DECISION: no fixed seed, so the same words can give a different spell, as a player would expect.
 *  The experiments set seeds, the game doesn't, except in the unattended run E5 (SpellForgeSubsystem).
 */
class FSpellLlmClient
{
public:
	DECLARE_DELEGATE_OneParam(FOnFinished, const FSpellLlmResult&);

	~FSpellLlmClient();

	/**
	 *  False if a call is already running or the game's data files are missing.
	 *  Seed: -1 for none; E5 sends 42 + repetition, as harness/run.py does.
	 */
	bool Start(const FString& Description, FOnFinished InOnFinished, int64 Seed = -1);

	/** Drops the running call; OnFinished is not called. */
	void Cancel();

	bool IsRunning() const { return Request.IsValid(); }

	/**
	 *  0 to 1, an estimate: a stream doesn't know its own length. The first 10 % pass while waiting
	 *  for the first token; after that the bar approaches 95 % as tokens arrive and jumps to the end
	 *  when the call finishes.
	 */
	float Progress() const;

	/** Tokens so far, estimated from the bytes received. */
	int32 ApproximateTokens() const;

	double ElapsedSeconds() const;

	FString ServerUrl() const;

	/** Reads the server-sent events of one answer. harness/backends/llama_server.py: parse_stream */
	static FSpellLlmResult ParseStream(const FString& Stream);

private:
	FHttpRequestPtr Request;
	FOnFinished OnFinished;
	double StartSeconds = 0.0;
	double FirstBytesSeconds = 0.0;
	uint64 BytesReceived = 0;
};
