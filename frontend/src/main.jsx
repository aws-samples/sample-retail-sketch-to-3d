import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { Amplify } from 'aws-amplify'
import { Authenticator } from '@aws-amplify/ui-react'
import '@aws-amplify/ui-react/styles.css'
import { amplifyConfig } from './amplify-config'
import App from './App.jsx'
import PhoneCapture from './components/PhoneCapture.jsx'
import { theme, components as authComponents, signUpFormFields } from './components/AuthTheme.jsx'
import PasswordRequirements from './components/PasswordRequirements.jsx'
import './index.css'

Amplify.configure(amplifyConfig)

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/capture/:token" element={<PhoneCapture />} />
        <Route path="*" element={
          <Authenticator.Provider>
            <div className="relative min-h-screen w-full overflow-x-hidden">
              <div className="relative z-10 w-full">
                <Authenticator
                  theme={theme}
                  components={authComponents}
                  formFields={signUpFormFields}
                  loginMechanisms={['email']}
                  signUpAttributes={['phone_number']}
                >
                  {({ signOut }) => (
                    <App signOut={signOut} />
                  )}
                </Authenticator>
                <PasswordRequirements />
              </div>
            </div>
          </Authenticator.Provider>
        } />
      </Routes>
    </BrowserRouter>
  </React.StrictMode>,
)
