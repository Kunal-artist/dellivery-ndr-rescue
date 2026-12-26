// Do not use the desk's API helper here. These requests go directly to Twilio.
export type CallCheck = {
  sid: string;
  token: string;
  phone?: { from: string; to: string; consent: boolean };
};
export type CallResult = { kind: 'ok' | 'error' | 'unknown'; text: string };
const error = (text: string): CallResult => ({ kind: 'error', text });
const uncertain: CallResult = {
  kind: 'unknown',
  text: 'No verified receipt. Check your Twilio call log before trying again. No automatic retry was made.',
};
const e164 = /^\+[1-9]\d{7,14}$/;
const reminder =
  '<Response><Say>Hello from Dellivery. This is a test reminder. Please open your delivery chat to choose another time or ask for help. No delivery has been changed.</Say></Response>';

export async function checkVoice(
  { sid, token, phone }: CallCheck,
  signal: AbortSignal,
): Promise<CallResult> {
  if (!/^AC[a-fA-F0-9]{32}$/.test(sid) || !/^[a-fA-F0-9]{32}$/.test(token))
    return error('Check the Account SID and Auth Token format.');
  if (phone) {
    if (!phone.consent || !e164.test(phone.from) || !e164.test(phone.to) || phone.from === phone.to)
      return error(
        'Confirm consent and use two different international numbers that start with +.',
      );
    if (phone.from.startsWith('+91') && phone.to.startsWith('+91'))
      return error('Calls to India require an international Twilio number.');
  }
  const account = 'https://api.twilio.com/2010-04-01/Accounts/' + sid;
  const options: RequestInit = {
    headers: { Authorization: 'Basic ' + btoa(sid + ':' + token) },
    credentials: 'omit',
    cache: 'no-store',
    redirect: 'error',
    referrerPolicy: 'no-referrer',
    signal: AbortSignal.any([signal, AbortSignal.timeout(20000)]),
  };
  let posting = false;
  try {
    if (phone) {
      const response = await fetch(account + '.json', options);
      if (!response.ok) return error('Could not verify your trial account. No call was requested.');
      const result = await response.json();
      if (result.sid !== sid || result.type !== 'Trial' || result.status !== 'active')
        return error('Only active trial accounts can place this call. No call was requested.');
      if (signal.aborted) return error('Request cancelled before dialing.');
    }
    const params = new URLSearchParams({
      From: phone?.from ?? '+15005550006',
      To: phone?.to ?? '+12025550123',
      Timeout: '20',
      TimeLimit: '30',
      ...(phone ? { Twiml: reminder } : { Url: 'https://demo.twilio.com/docs/voice.xml' }),
    });
    posting = true;
    const receipt = await fetch(account + '/Calls.json', {
      ...options,
      method: 'POST',
      body: params,
    });
    if (receipt.status >= 400 && receipt.status < 500) {
      return error(
        phone
          ? 'Twilio declined the request. Check your verified destination, trial number and voice permissions.'
          : 'Twilio declined the simulation. Use your Test Account SID and Test Auth Token.',
      );
    }
    if (!receipt.ok) return uncertain;
    const call = await receipt.json();
    if (
      call.account_sid !== sid ||
      !/^CA[\da-f]{32}$/i.test(call.sid) ||
      !['queued', 'initiated', 'ringing', 'in-progress', 'completed'].includes(call.status)
    )
      return uncertain;
    return {
      kind: 'ok',
      text: phone
        ? 'Twilio accepted the call. Check your phone and Twilio call log to confirm delivery.'
        : 'Twilio accepted the simulation. No phone was called.',
    };
  } catch {
    return posting
      ? uncertain
      : error('Could not reach Twilio to verify the trial. No call was requested.');
  }
}
