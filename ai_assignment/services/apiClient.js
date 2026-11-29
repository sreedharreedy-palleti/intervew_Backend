import axios from 'axios';

/**
 * Dedicated API Client for AI Assignment Module.
 * Connects directly to the production Render backend API.
 */
export const API_BASE_URL =
  (typeof import.meta !== 'undefined' && (import.meta.env?.VITE_API_BASE_URL || import.meta.env?.VITE_BACKEND_URL || import.meta.env?.VITE_API_URL)) ||
  'https://intervew-backend.onrender.com';

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 120000,
});

apiClient.interceptors.request.use((config) => {
  const token =
    (typeof sessionStorage !== 'undefined' && sessionStorage.getItem('token')) ||
    (typeof localStorage !== 'undefined' && localStorage.getItem('token'));
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  if (config.data instanceof FormData) {
    delete config.headers['Content-Type'];
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    let message = 'An unexpected error occurred. Please try again.';
    if (error.response?.data?.detail) {
      message = typeof error.response.data.detail === 'string'
        ? error.response.data.detail
        : JSON.stringify(error.response.data.detail);
    } else if (error.response?.data?.message) {
      message = error.response.data.message;
    } else if (error.code === 'ERR_NETWORK') {
      message = 'Cannot connect to backend server. Please verify your internet connection or backend status at intervew-backend.onrender.com.';
    } else if (error.message) {
      message = error.message;
    }
    const err = new Error(message);
    err.statusCode = error.response?.status;
    err.original = error;
    return Promise.reject(err);
  }
);

export default apiClient;
