const err = () => Promise.reject(new Error('axios stub: no network in harness'))
const inst = { get: err, post: err, put: err, patch: err, delete: err, interceptors: { request: { use() {} }, response: { use() {} } }, defaults: { headers: { common: {} } } }
const axios = { ...inst, create: () => inst }
export default axios
