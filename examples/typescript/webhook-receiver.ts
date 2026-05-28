import crypto from 'node:crypto';
import type { IncomingHttpHeaders } from 'node:http';

const webhookSecret = process.env.CONTRO1_WEBHOOK_SECRET!;
const maxSkewSeconds = 300;
const seenDeliveryIds = new Set<string>();

export function verifyContro1Signature(rawBody: Buffer, headers: IncomingHttpHeaders): boolean {
  const signature = String(headers['x-centcom-signature'] || '');
  const timestamp = String(headers['x-centcom-timestamp'] || '');
  const ts = Number(timestamp);
  if (!signature || !Number.isFinite(ts)) return false;
  if (Math.abs(Math.floor(Date.now() / 1000) - ts) > maxSkewSeconds) return false;

  const expected = crypto
    .createHmac('sha256', webhookSecret)
    .update(`${timestamp}.${rawBody.toString('utf8')}`)
    .digest('hex');

  const expectedBuffer = Buffer.from(expected);
  const signatureBuffer = Buffer.from(signature);
  return expectedBuffer.length === signatureBuffer.length && crypto.timingSafeEqual(expectedBuffer, signatureBuffer);
}

export function handleContro1Callback(rawBody: Buffer, headers: IncomingHttpHeaders) {
  if (!verifyContro1Signature(rawBody, headers)) {
    return { status: 401, body: { ok: false, error: 'invalid_signature' } };
  }

  const deliveryId = String(headers['x-centcom-request-id'] || '');
  if (!deliveryId || seenDeliveryIds.has(deliveryId)) {
    return { status: 409, body: { ok: false, error: 'duplicate_delivery' } };
  }
  seenDeliveryIds.add(deliveryId);

  const event = JSON.parse(rawBody.toString('utf8'));
  if (event.status === 'approved') {
    return { status: 200, body: { ok: true, action: 'resume' } };
  }

  return { status: 200, body: { ok: true, action: 'fail_closed', status: event.status } };
}
