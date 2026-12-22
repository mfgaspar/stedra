/** IPC channel names shared by main and preload. */
export const IPC = {
  serversGet: 'stedra:servers:get',
  serversSet: 'stedra:servers:set',
  tokensGet: 'stedra:tokens:get',
  tokensSet: 'stedra:tokens:set',
  tokensClear: 'stedra:tokens:clear',
  authSignIn: 'stedra:auth:signIn',
  authRefresh: 'stedra:auth:refresh',
  notificationsShow: 'stedra:notifications:show',
  openExternal: 'stedra:openExternal',
} as const
