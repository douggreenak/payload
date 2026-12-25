// Talks to the bundled payload-engine over pipes: one JSON object per line.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace Payload;

public record Device(string name, int next, string pattern = "", string skip = "", bool keep_folders = false,
                     string recognise = "", string? was = null); // was: the name before it was edited
public record Config(string destination, bool delete_after, List<Device> devices,
                     string marker = " (INCOMPLETE)", string card_names = "", string ignore_names = "",
                     bool check_updates = true);
public record Volume(string path, string label, bool card, bool drive = false, double free = 0);
public record JobResult(List<string> problems, string open = "");
public record Job(string state, string? phase, double? done, double? total, string? file,
                  string? message, JobResult? result, string? note = null, string? closing = null);
public record UpdateInfo(string state, int id, bool manual, string? version = null,
                         string? notes = null, string? message = null, double? done = null);
public record EngineState(string version, Config config, List<Volume> volumes, Job job,
                          List<Device>? templates = null, UpdateInfo? update = null);
public record FlowGroup(string key, string label, int count, double bytes, string? device, string how, string why);
public record FlowFolder(string device, string folder, int count, double bytes, int skipped);
public record FlowInfo(List<FlowGroup> groups, List<FlowFolder> folders, int left, int unassigned);
public record Fate(string fate, string button);
public record Question(string title, string body);
public record Added(string name);
public record Preview(string text, int count, bool ready, FlowInfo flow, string warning, string token,
                      Fate keep, Fate delete, Question? confirm);
public record Found(string text);
public record LearnRow(string label, string types, int count, string folders, List<string> keys, string device, string also);
public record LearnScan(List<LearnRow> rows, List<string> names, string text);
public record Learned(string message);

public sealed class EngineException : Exception
{
    public EngineException(string message) : base(message) { }
}

public sealed class Engine
{
    private readonly Process process;
    private readonly SemaphoreSlim turn = new(1, 1);
    private int count;

    public Engine()
    {
        var path = Environment.GetEnvironmentVariable("PAYLOAD_ENGINE")
            ?? Path.Combine(AppContext.BaseDirectory, "engine", "payload-engine.exe");
        process = Process.Start(new ProcessStartInfo(path)
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            StandardInputEncoding = new UTF8Encoding(false),
            StandardOutputEncoding = new UTF8Encoding(false),
        })!;
    }

    public async Task<JsonElement> Send(string command, Dictionary<string, object>? arguments = null)
    {
        await turn.WaitAsync();
        try
        {
            var request = arguments ?? new Dictionary<string, object>();
            request["id"] = ++count;
            request["cmd"] = command;
            await process.StandardInput.WriteAsync(JsonSerializer.Serialize(request) + "\n");
            await process.StandardInput.FlushAsync();
            var line = await process.StandardOutput.ReadLineAsync()
                ?? throw new EngineException("The copy engine stopped. Reopen Payload.");
            var reply = JsonDocument.Parse(line).RootElement;
            if (reply.TryGetProperty("error", out var error))
                throw new EngineException(error.GetString() ?? "Unknown engine error");
            return reply.GetProperty("ok").Clone();
        }
        catch (IOException)
        {
            throw new EngineException("The copy engine stopped. Reopen Payload.");
        }
        finally
        {
            turn.Release();
        }
    }

    public async Task<T> Send<T>(string command, Dictionary<string, object>? arguments = null) =>
        (await Send(command, arguments)).Deserialize<T>()!;

    /// Closing the pipe stops any copy safely; wait for the engine to finish.
    public void Shutdown()
    {
        try { process.StandardInput.Close(); } catch (IOException) { }
        process.WaitForExit();
    }
}
