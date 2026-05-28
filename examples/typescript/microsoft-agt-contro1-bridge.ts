type PolicyDecision = {
  decision: 'allow' | 'deny' | 'require_approval';
  policy_name?: string;
  policy_version?: string;
  rule_id?: string;
  reason?: string;
  risk_level?: 'low' | 'medium' | 'high' | 'critical';
  approval_comment_required?: boolean;
  routing?: { required_role?: string; priority?: 'low' | 'normal' | 'high' | 'urgent'; sla_minutes?: number };
};

type ToolCall = {
  id: string;
  run_id?: string;
  workflow_id?: string;
  name: string;
  action_type?: string;
  resource?: string;
  environment?: string;
  summary?: string;
  input?: unknown;
  correlation_id?: string;
};

const baseUrl = process.env.CONTRO1_BASE_URL || 'https://api.contro1.com/api/centcom/v1';
const apiKey = process.env.CONTRO1_API_KEY!;
const webhookUrl = process.env.CONTRO1_WEBHOOK_URL!;

export async function createContro1Approval(policyDecision: PolicyDecision, toolCall: ToolCall) {
  if (policyDecision.decision !== 'require_approval') {
    return { skipped: true, reason: `policy decision was ${policyDecision.decision}` };
  }

  const ruleId = policyDecision.rule_id || 'unknown-rule';
  const ruleReason = policyDecision.reason || 'Policy requires approval';
  const runId = toolCall.run_id || toolCall.id;
  const externalRequestId = `agt:${runId}:${ruleId}`;

  const body = {
    title: `Approve governed tool call: ${toolCall.name}`,
    request_type: 'approval',
    source: {
      integration: 'microsoft-agent-governance-toolkit',
      framework: 'microsoft-agt',
      workflow_id: toolCall.workflow_id || 'agent-workflow',
      run_id: runId,
    },
    context: {
      tool_name: toolCall.name,
      tool_input: toolCall.input,
      action_type: toolCall.action_type || toolCall.name,
      resource: toolCall.resource,
      environment: toolCall.environment || 'production',
      summary: toolCall.summary || ruleReason,
    },
    continuation: { mode: 'decision', webhook_url: webhookUrl },
    risk_level: policyDecision.risk_level || 'high',
    policy_trigger: ruleReason,
    policy_context: {
      source: 'microsoft_agt',
      policy_name: policyDecision.policy_name || 'production-policy',
      rule_id: ruleId,
      rule_reason: ruleReason,
      policy_version: policyDecision.policy_version,
      enforcement: 'require_approval',
    },
    approval_comment_required: policyDecision.approval_comment_required ?? true,
    external_request_id: externalRequestId,
    correlation_id: toolCall.correlation_id || runId,
    routing: policyDecision.routing || { required_role: 'manager', priority: 'urgent' },
  };

  const response = await fetch(`${baseUrl}/requests`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${apiKey}`,
      'Content-Type': 'application/json',
      'Idempotency-Key': externalRequestId,
    },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    throw new Error(`Contro1 request failed: ${response.status} ${await response.text()}`);
  }

  return response.json();
}
