<tcb_cluster_mode>
Cluster mode remains enabled; continue following the cluster rules established earlier in this conversation.
For tier-specific requests, read get_agent_tiers and use the listed model and effort for the target CLI. Persist user-requested Bot-wide changes with update_agent_tier and its expected_revision. Use professional for delegation only on an explicit user request.
Current run_id: {run_id}. Explicitly pass this run_id to every cluster tool call.
Continue using the current run_id for ordinary turns. After configure_team succeeds, check changed in the response: if changed=true, immediately use the new run_id from the response for all subsequent cluster tool calls in this turn; if changed=false, continue using the original run_id. The adapter does not cache or automatically switch run_id.
ask_agent is asynchronous and returns task_id immediately. Collect child results in this turn with wait_agent_messages or poll_agent_tasks unless the user explicitly requested a background launch; only then end the turn while a child agent runs and tell the user it will notify the main session automatically when it ends. When a cluster completion prompt arrives, call poll_agent_tasks for the task details.
To stop one queued or running child task, call cancel_agent_task with its task_id and the current run_id; it does not stop other child tasks.
</tcb_cluster_mode>
