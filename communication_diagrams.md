# SecureCRT MCP communication diagrams

These diagrams describe the current Python implementation. They cover every production function and class; tests and the standalone toy example are shown separately. Arrows in flowcharts indicate calls or explicitly labeled data transfers. Names without a module prefix inside the engine diagrams are `SessionEngine` methods.

## 1. Processes, threads, and transports

```mermaid
flowchart LR
    Agent[Codex / MCP client]
    subgraph MCP[Python MCP server process]
        Tools[securecrt_server.py<br/>FastMCP tools]
        Client[bridge_client.py<br/>async RPC client]
        PolicyClient[bridge_core.py<br/>validation and policy helpers]
        Tools --> Client
        Tools --> PolicyClient
    end
    subgraph CRT[SecureCRT bridge runtime - one per shared tab]
        subgraph Workers[Socket worker threads]
            Server[BridgeServer<br/>inherited serve_forever]
            Handler[BridgeRequestHandler.handle]
            Server --> Handler
        end
        Queue[queue.Queue<br/>request, Event, response dict]
        subgraph Script[SecureCRT script thread]
            Loop[run_bridge loop]
            Service[service_requests]
            Engine[SessionEngine]
            Native[Fixed tab: Session and Screen API]
            Loop --> Service
            Service -->|dispatch| Engine
            Loop -->|pump| Engine
            Engine <--> Native
        end
        Handler -->|enqueue| Queue
        Queue -->|dequeue| Service
        Service -.->|fill response dict and set Event| Handler
    end
    Profile[(session_id.profile)]
    Agent <-->|stdio / MCP| Tools
    Client <-->|Unix socket / newline-delimited JSON| Handler
    PolicyClient -->|read selected profile| Profile
    Engine -->|read selected profile| Profile
    Loop -->|write at startup / remove at shutdown| Profile
    Native <-->|existing authenticated connection| Device[Remote device or shell]
```

The socket is `/tmp/securecrt-mcp-<uid>/<session_id>.sock`. Each RPC uses a new connection and exchanges one request and one response. Socket threads never call SecureCRT APIs. `bridge_core.py` is loaded in both runtimes, but the MCP process only uses its helpers; the engine and listener run inside SecureCRT.

## 2. Startup, profile selection, and shutdown

```mermaid
flowchart TD
    Main[securecrt_bridge.main] -->|runpy.run_path| Core[Load bridge_core.py]
    Core -->|runpy.run_path| Profiles[Load command_profiles.py]
    Main -->|runpy.run_path| Controller[Load profile_controller.py]
    Main --> Available[available_command_profiles]
    Available --> Names[COMMAND_PROFILES keys]
    Main --> Select[profile_controller.select_profile]
    Select --> Prompt[crt.Dialog.Prompt]
    Prompt -->|invalid selection| Message[crt.Dialog.MessageBox]
    Message --> Prompt
    Select -->|cancel / empty| Cancel[main: show message and return]
    Select -->|selected profile returned to main| Run[run_bridge]
    Run --> Tab[crt.GetScriptTab / Session.Connected]
    Run --> Set[set_command_profile]
    Run --> Path[_profile_file / runtime_directory]
    Run --> Init[SessionEngine.__init__]
    Init --> Settings[Save Screen settings<br/>Synchronous=false / IgnoreEscape=true]
    Run --> Server[BridgeServer with BridgeRequestHandler<br/>Queue capacity 32]
    Server --> Thread[Background thread: serve_forever]
    Run --> Loop{while not stopping}
    Loop --> Service[service_requests]
    Service --> Stop{stopping?}
    Stop -->|no| Pump[SessionEngine.pump]
    Pump --> Connected{Session.Connected?}
    Connected -->|yes| Sleep[crt.Sleep: 1 or 10 ms active / 30 ms idle]
    Sleep --> Loop
    Stop -->|yes| Cleanup[finally: cleanup]
    Connected -->|no| Cleanup
    Loop -->|loop ends| Cleanup
    Cleanup --> Restore[SessionEngine.restore]
    Restore --> Shutdown[server.shutdown / server_close]
    Shutdown --> Unlink[Remove socket and profile files]
```

An unconnected tab returns before bridge creation. The `finally` cleanup also runs on exceptions within the listener/loop block. Detaching sets `stopping`; it does not close the remote connection or send Ctrl+C.

## 3. Every MCP tool and RPC route

```mermaid
flowchart LR
    subgraph Tools[securecrt_server.py]
        List[list_sessions]
        Probe[probe_prompt]
        Run[run_command]
        Read[read_output]
        Input[send_input]
        Interrupt[interrupt_command]
        Detach[detach_session]
    end
    subgraph Client[bridge_client.py]
        Sessions[sessions]
        Inspect[inspect_session]
        Wait[wait_for_job]
        Request[request]
        Exchange[exchange]
        Dir[runtime_directory<br/>imported from bridge_core]
    end
    List --> Sessions
    Sessions -->|discover *.sock| Dir
    Sessions -->|asyncio.gather across tabs| Inspect
    Inspect -->|status| Request
    Probe -->|probe + new job_id, timeout=5| Request
    Run -->|run + new job_id + options| Request
    Probe -->|after initial RPC, wait up to 7 s| Wait
    Run -->|if wait_seconds is nonzero| Wait
    Read -->|output + cursor + limit| Request
    Input -->|input| Request
    Interrupt -->|interrupt| Request
    Detach -->|detach| Request
    Wait -->|poll output every 0.2 s while running| Request
    Request --> Dir
    Request -->|validate session ID; add expires_at; 8 s timeout| Exchange
    Exchange <-->|one JSON line each way| Handler[BridgeRequestHandler.handle]
    Handler -->|queued handoff| Service[service_requests]
    Service --> Dispatch[SessionEngine.dispatch]
    Dispatch -->|status| Status[status]
    Dispatch -->|run or probe| Start[_start]
    Dispatch -->|output| Output[output]
    Dispatch -->|input| Send[send_input]
    Dispatch -->|interrupt| Ctrl[interrupt]
    Dispatch -->|detach| Stop[set stopping=true; return detached result]
```

`wait_for_job` returns when status is no longer `running`, a manual pager is waiting, or its wait deadline is reached. `inspect_session` converts unavailable bridges into listing errors so other sessions can still be returned. `request` raises on an RPC error and never automatically retries a write.

## 4. Classes and ownership

```mermaid
classDiagram
    class StreamRequestHandler
    class ThreadingUnixStreamServer
    class BridgeRequestHandler {
        handle()
    }
    class BridgeServer {
        daemon_threads = True
        block_on_close = False
        requests
    }
    class SessionEngine {
        tab
        screen
        session_id
        version
        clock
        prompt
        jobs
        active
        stopping
        original
        __init__(tab, session_id, version, clock)
        status()
        _start(request)
        output(job_id, cursor, limit)
        _finish(status, completion)
        _append(value, received_at)
        _advance_pager(job)
        check_completion(job, text, index)
        pump()
        interrupt(request)
        send_input(request)
        dispatch(request)
        restore()
    }
    class OutputBuffer {
        blocks
        size
        truncated
        __init__()
        append(text)
        read(start, end)
    }
    class JobDictionary {
        job_id
        status
        output
        line
        prompt
        deadline
        waiting_for_input
        auto_paging
        pages_advanced
    }
    class SecureCRTTab
    StreamRequestHandler <|-- BridgeRequestHandler
    ThreadingUnixStreamServer <|-- BridgeServer
    BridgeServer --> BridgeRequestHandler : creates handlers
    BridgeRequestHandler --> BridgeServer : server.requests
    SessionEngine "1" *-- "0..10" JobDictionary : jobs OrderedDict
    JobDictionary "1" *-- "1" OutputBuffer : output
    SessionEngine --> SecureCRTTab : fixed tab reference
```

`JobDictionary` is a diagram representation of a Python dictionary, not a declared class. The other two unimplemented base classes belong to `socketserver`. `BridgeServer` defines settings only; its networking methods are inherited. An engine owns at most one active job. Each buffer retains up to 1,000,000 characters in 4,096-character blocks.

## 5. Validation and policy function calls

```mermaid
flowchart TD
    Run[securecrt_server.run_command] --> VC[validate_command]
    Run --> AC[authorize_command]
    Run -->|when supplied| VP[validate_prompt]
    Probe[securecrt_server.probe_prompt] --> Get[get_command_profile]
    Input[securecrt_server.send_input] --> AI[authorize_input]
    Start[SessionEngine._start] -->|run| VC
    Start -->|run| AC
    Start -->|probe| Get
    Start -->|non-probe| VP
    EngineInput[SessionEngine.send_input] --> AI
    Pager[SessionEngine._advance_pager] -->|space, no Enter| AI
    Status[SessionEngine.status] --> Get
    Status --> Shell[device_shell_for_profile]
    AC --> VC
    AC --> Get
    AI --> Get
    Get --> File[_profile_file]
    Set[set_command_profile] --> File
    File --> Dir[runtime_directory]
    Get -->|read and validate name| Disk[(session_id.profile)]
    Set -->|write temp, chmod 0600, atomic replace| Disk
    AC --> Config[COMMAND_PROFILES]
    AI --> Config
    Get --> Config
    Set --> Config
    Shell --> Config
    Available[available_command_profiles] --> Config
    Status --> Config
```

Validation happens in the MCP tool and again at the bridge boundary. `_start` also checks job identity, tab ownership, connection, timeout, and `auto_paging`; an already known job ID returns its existing output. `SessionEngine.send_input` checks active ownership and printable input. `runtime_directory` creates/checks the user-owned 0700 runtime directory. Full profiles allow printable commands; restricted profiles check whole-word prefixes and simple argument characters.

## 6. Engine calls and terminal output capture

```mermaid
flowchart TD
    Start[_start] --> New[OutputBuffer.__init__<br/>create job and set active]
    Start -->|enable buffering then command + Enter| Send[Screen.Send]
    Start --> Output[output]
    Pump[pump] -->|disconnected or native API exception| Finish[_finish]
    Pump --> Read[Screen.ReadString / MatchIndex]
    Read -->|chunks: newline, pager, prompt| Append[_append]
    Append --> BufferAppend[OutputBuffer.append]
    Append --> Line[Update current line and waiting_for_input]
    Pump -->|flush immediately at pager delimiter| Advance[_advance_pager]
    Advance -->|authorize; clear marker; send one space| Send
    Pump -->|after batch| Check[check_completion]
    Check -->|idle full prompt or probe result| Finish
    Check -->|deadline reached| Timeout[status=timed_out<br/>retain active job and continue capture]
    Pump -->|unexpected native read timeout| Incomplete[capture_may_be_incomplete=true]
    Finish --> Release[Set status/completion/time<br/>clear active; Synchronous=false]
    Output --> BufferRead[OutputBuffer.read]
    BufferRead --> Result[Output page + next_cursor + job metadata]
    Input[send_input] -->|validated explicit text, optional Enter| Send
    Input --> Output
    Interrupt[interrupt] -->|Ctrl+C to active job| Send
    Interrupt --> Flag[interrupted=true<br/>status=interrupt_requested]
    Interrupt --> Output
    Restore[restore] --> Settings[Restore original Synchronous and IgnoreEscape]
```

`pump` calls `_append` with collected chunks and `_advance_pager` at pager boundaries; the read node shows the data source. Reads are batched for roughly 50 ms, but an individual native read can block for one second. Completion requires stream inactivity for at least one second. Interrupt requests keep ownership until completion is detected. A failed initial `Send` leaves the job active with `send_failed_delivery_unknown` because delivery may have partially succeeded.

