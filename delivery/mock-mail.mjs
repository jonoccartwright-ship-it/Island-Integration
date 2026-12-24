import { handleConsultation } from './consultation.mjs';

export function mockHandler(origin, mode) {
  if (!['accept', 'reject', 'unconfigured'].includes(mode)) throw new Error('Invalid preview mode');
  const env = { CONSULTATION_PREVIEW_ORIGIN: origin };
  if (mode !== 'unconfigured') {
    env.RESEND_API_KEY = crypto.randomUUID();
    env.CONSULTATION_FROM = 'preview@example.invalid';
  }
  const fakeSend = async () => mode === 'accept'
    ? Response.json({ id: 'local-preview' })
    : Response.json({}, { status: 503 });
  return request => handleConsultation(request, env, fakeSend);
}
