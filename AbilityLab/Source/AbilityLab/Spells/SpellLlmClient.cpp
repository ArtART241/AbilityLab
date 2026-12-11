#include "SpellLlmClient.h"

#include "HttpModule.h"
#include "Interfaces/IHttpResponse.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Misc/Paths.h"
#include "SpellValidator.h"

namespace
{
	constexpr TCHAR DefaultUrl[] = TEXT("http://127.0.0.1:8080");

	// For the progress estimate only.
	constexpr double BytesPerToken = 300.0;          // one streamed event, measured on llama-server b11669
	constexpr double ExpectedTokens = 250.0;         // median of a program on the dev set: about 100-250
	constexpr double ExpectedFirstTokenSeconds = 3.0;

	/** Generous, because a cold model can take a while; a dead server fails at once anyway. */
	constexpr float TotalTimeoutSeconds = 600.f;

	void AppendNumberField(FString& Body, const FSpellJson& Object, const TCHAR* Field)
	{
		if (const FSpellJson* Value = Object.Find(Field))
		{
			Body += FString::Printf(TEXT(",\"%s\":%.17g"), Field, Value->Number);
		}
	}

	FString BuildBody(const FSpellData& Data, const FString& Description, int64 Seed)
	{
		FString Body = TEXT("{\"messages\":[");
		const FSpellJson* Messages = Data.Runtime->Find(TEXT("messages"));
		if (Messages)
		{
			for (const TSharedPtr<FSpellJson>& Message : Messages->Items)
			{
				Body += TEXT("{\"role\":") + FSpellJson::Quote(Message->StringOf(TEXT("role")))
					+ TEXT(",\"content\":") + FSpellJson::Quote(Message->StringOf(TEXT("content"))) + TEXT("},");
			}
		}
		Body += TEXT("{\"role\":\"user\",\"content\":") + FSpellJson::Quote(Description) + TEXT("}]");
		Body += TEXT(",\"stream\":true,\"cache_prompt\":true");
		if (const FSpellJson* Sampling = Data.Runtime->Find(TEXT("sampling")))
		{
			AppendNumberField(Body, *Sampling, TEXT("temperature"));
			AppendNumberField(Body, *Sampling, TEXT("top_p"));
			AppendNumberField(Body, *Sampling, TEXT("max_tokens"));
		}
		if (Seed >= 0)
		{
			Body += FString::Printf(TEXT(",\"seed\":%lld"), Seed);
		}
		// our grammar instead of the schema: llama.cpp's own grammar from a schema allows whitespace,
		// which made spells a third to half slower (docs/dsl-v0.3-draft.md, decision 11)
		Body += TEXT(",\"grammar\":") + FSpellJson::Quote(Data.GrammarText);
		Body += TEXT("}");
		return Body;
	}

	int32 IntOf(const FSpellJson& Object, const TCHAR* Field)
	{
		const FSpellJson* Value = Object.Find(Field);
		return Value && Value->IsNumber() ? static_cast<int32>(Value->Number) : 0;
	}
}

FSpellLlmClient::~FSpellLlmClient()
{
	Cancel();
}

FString FSpellLlmClient::ServerUrl() const
{
	FString Url = DefaultUrl;
	FParse::Value(FCommandLine::Get(), TEXT("SpellLlmUrl="), Url);
	return Url;
}

bool FSpellLlmClient::Start(const FString& Description, FOnFinished InOnFinished, int64 Seed)
{
	const FSpellData* Data = FSpellData::Get();
	if (IsRunning() || !Data)
	{
		return false;
	}
	OnFinished = InOnFinished;
	StartSeconds = FPlatformTime::Seconds();
	FirstBytesSeconds = 0.0;
	BytesReceived = 0;

	Request = FHttpModule::Get().CreateRequest();
	Request->SetURL(ServerUrl() + TEXT("/v1/chat/completions"));
	Request->SetVerb(TEXT("POST"));
	Request->SetHeader(TEXT("Content-Type"), TEXT("application/json"));
	Request->SetContentAsString(BuildBody(*Data, Description, Seed));
	Request->SetTimeout(TotalTimeoutSeconds);

	// both called on the game thread, and only while this object owns the request (see Cancel)
	Request->OnRequestProgress64().BindLambda([this](FHttpRequestPtr, uint64, uint64 Received)
	{
		if (Received > 0 && BytesReceived == 0)
		{
			FirstBytesSeconds = FPlatformTime::Seconds() - StartSeconds;
		}
		BytesReceived = Received;
	});
	Request->OnProcessRequestComplete().BindLambda([this](FHttpRequestPtr, FHttpResponsePtr Response, bool bConnected)
	{
		FSpellLlmResult Result;
		if (!bConnected || !Response.IsValid())
		{
			Result.Error = FString::Printf(TEXT("no connection to the LLM server at %s; is llama-server running?"), *ServerUrl());
		}
		else if (Response->GetResponseCode() != 200)
		{
			Result.Error = FString::Printf(TEXT("LLM server answered %d: %s"), Response->GetResponseCode(), *Response->GetContentAsString().Left(200));
		}
		else
		{
			Result = ParseStream(Response->GetContentAsString());
		}
		Result.TotalSeconds = FPlatformTime::Seconds() - StartSeconds;
		Result.FirstBytesSeconds = FirstBytesSeconds;

		Request.Reset();
		const FOnFinished Finished = OnFinished; // the callback may start the next call
		OnFinished.Unbind();
		Finished.ExecuteIfBound(Result);
	});

	if (!Request->ProcessRequest())
	{
		Request->OnRequestProgress64().Unbind();
		Request->OnProcessRequestComplete().Unbind();
		Request.Reset();
		FSpellLlmResult Result;
		Result.Error = TEXT("the HTTP request could not be started");
		const FOnFinished Finished = OnFinished;
		OnFinished.Unbind();
		Finished.ExecuteIfBound(Result);
	}
	return true;
}

void FSpellLlmClient::Cancel()
{
	if (Request.IsValid())
	{
		Request->OnRequestProgress64().Unbind();
		Request->OnProcessRequestComplete().Unbind();
		Request->CancelRequest();
		Request.Reset();
	}
	OnFinished.Unbind();
}

int32 FSpellLlmClient::ApproximateTokens() const
{
	return static_cast<int32>(static_cast<double>(BytesReceived) / BytesPerToken);
}

double FSpellLlmClient::ElapsedSeconds() const
{
	return IsRunning() ? FPlatformTime::Seconds() - StartSeconds : 0.0;
}

float FSpellLlmClient::Progress() const
{
	if (!IsRunning())
	{
		return 0.f;
	}
	if (BytesReceived == 0)
	{
		return static_cast<float>(FMath::Min(ElapsedSeconds() / ExpectedFirstTokenSeconds, 1.0) * 0.1);
	}
	return static_cast<float>(0.1 + 0.85 * (1.0 - FMath::Exp(-ApproximateTokens() / ExpectedTokens)));
}

FSpellLlmResult FSpellLlmClient::ParseStream(const FString& Stream)
{
	FSpellLlmResult Result;
	TArray<FString> Lines;
	Stream.ParseIntoArrayLines(Lines, true);

	FString ServerError;
	for (const FString& Line : Lines)
	{
		if (!Line.StartsWith(TEXT("data: "), ESearchCase::CaseSensitive))
		{
			if (Line.StartsWith(TEXT("error: "), ESearchCase::CaseSensitive))
			{
				ServerError = Line;
			}
			continue;
		}
		const FString Payload = Line.Mid(6).TrimStartAndEnd();
		if (Payload == TEXT("[DONE]"))
		{
			break;
		}
		FString ParseError;
		const TSharedPtr<FSpellJson> Chunk = FSpellJson::Parse(Payload, ParseError);
		if (!Chunk || !Chunk->IsObject())
		{
			continue;
		}
		if (Chunk->Has(TEXT("error")))
		{
			ServerError = Payload;
		}
		// llama-server names the model as it was started (a path) and its build in every chunk
		const FString Model = Chunk->StringOf(TEXT("model"));
		if (!Model.IsEmpty())
		{
			Result.Model = FPaths::GetCleanFilename(Model);
		}
		const FString Build = Chunk->StringOf(TEXT("system_fingerprint"));
		if (!Build.IsEmpty())
		{
			Result.ServerBuild = Build;
		}
		if (const FSpellJson* Timings = Chunk->Find(TEXT("timings")))
		{
			Result.PromptTokens = IntOf(*Timings, TEXT("prompt_n"));
			Result.CachedTokens = IntOf(*Timings, TEXT("cache_n"));
			Result.OutputTokens = IntOf(*Timings, TEXT("predicted_n"));
			if (const FSpellJson* PerSecond = Timings->Find(TEXT("predicted_per_second")))
			{
				Result.TokensPerSecond = PerSecond->Number;
			}
		}
		const FSpellJson* Choices = Chunk->Find(TEXT("choices"));
		if (!Choices || !Choices->IsArray())
		{
			continue;
		}
		for (const TSharedPtr<FSpellJson>& Choice : Choices->Items)
		{
			if (const FSpellJson* Delta = Choice->Find(TEXT("delta")))
			{
				Result.ReasoningChars += Delta->StringOf(TEXT("reasoning_content")).Len();
				Result.Text += Delta->StringOf(TEXT("content"));
			}
			const FString Finish = Choice->StringOf(TEXT("finish_reason"));
			if (!Finish.IsEmpty())
			{
				Result.FinishReason = Finish;
			}
		}
	}

	Result.bOk = ServerError.IsEmpty();
	Result.Error = ServerError.Left(200);
	return Result;
}
