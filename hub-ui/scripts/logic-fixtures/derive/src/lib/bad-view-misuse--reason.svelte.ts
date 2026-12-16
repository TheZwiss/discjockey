import { view, type ViewReason } from '$lib/view';

const reason = 'layout' as ViewReason;
export const picked = $state(view(0, reason));
