import { handleConsultation } from './consultation.mjs';

export function mockHandler(origin, mode) {
  if (!['accept', 'reject', 'unconfigured'].includes(mode)) throw new Error('Invalid preview mode');
  const env = { CONSULTATION_PREVIEW_ORIGIN: origin };
  if (mode !== 'unconfigured') {
    env.EMAIL = {
      async send() {
        if (mode === 'reject') throw new Error('Simulated mail rejection');
        return { messageId: 'local-preview' };
      }
    };
  }
  return request => handleConsultation(request, env);
}
