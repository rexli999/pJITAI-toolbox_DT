import urllib.request, json 
import numpy as np
from statistics import NormalDist
from scipy.linalg import block_diag
from scipy.stats import t
#from copy import deepcopy

# This file is currently wrong in that it needs to be modified to be workable with the interface

# Setup default parameters
# The default values won't be changed by the user. Only the algorithm designer (e.g., Susan's students) may want to change them.
_default_mu = 0.0
_default_sigma = 3.16
_default_sigma_2 = 9.9856
_default_sigma0_2 =9.9856
_default_L = 5
_default_beta_sigma0_2 = 1.0 

def _is_blank(value):
    return value is None or (isinstance(value, str) and value.strip() == '')


def _to_float(value, default):
    """Parse a user-entered number; fall back to the default when it is blank."""
    if _is_blank(value):
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _require_float(section, field, label):
    """Parse a value that has no sensible default; raise a readable error if it is missing."""
    value = section.get(field) if section else None
    if _is_blank(value):
        raise ValueError(f"missing value '{field}' for {label}")
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValueError(f"invalid value '{value}' for '{field}' ({label})")


# The dictionary will have the covariate name as the key and the value from the UI as the value
def compute_probability(data, action_state_dict):
    # do something with the parameters_json
    num_states=len(data['covariates'])
    action_center_ind=np.zeros((num_states,1))
    state_lower=np.zeros((num_states,1))
    state_upper=np.zeros((num_states,1))
    
    # need to be updated for the intercept too
    alpha0_mu=[]
    alpha0_std_Sigma=[]
    beta_mu=[]
    beta_std_Sigma=[]
    default_alpha_ind=[] 
    default_beta_ind=[]
    default_alpha_std_ind=[] 
    default_beta_std_ind=[] 
    
    action_state_name=[]

    # Set up parameters in the covariates
    count=0
    for i in data['covariates']:

        cov = data['covariates'][i]
        cov_label = f"covariate '{cov.get('covariate_name', i)}'"
        state_lower[count]=_require_float(cov, 'covariate_min_val', cov_label)
        state_upper[count]=_require_float(cov, 'covariate_max_val', cov_label)
        alpha0_mu.append( _to_float(cov.get('main_effect_prior_mean'), _default_mu) )
        alpha0_std_Sigma.append( _to_float(cov.get('main_effect_prior_standard_deviation'), _default_sigma) )

        # Check if the mean and the std are default values
        if(alpha0_mu[-1]==_default_mu):
            default_alpha_ind.append(1)
        else:
            default_alpha_ind.append(0)
        if(alpha0_std_Sigma[-1]==_default_sigma):
            default_alpha_std_ind.append(1)
        else:
            default_alpha_std_ind.append(0)

        if(cov.get('tailoring_variable')=='yes'):
            action_center_ind[count]=1
            action_state_name.append(cov['covariate_name'])
            beta_mu.append( _to_float(cov.get('interaction_coefficient_prior_mean'), _default_mu) )
            beta_std_Sigma.append( _to_float(cov.get('interaction_coefficient_prior_standard_deviation'), _default_sigma) )

            # Check if the mean and the std are default values
            if(beta_mu[-1]==_default_mu):
                default_beta_ind.append(1)
            else:
                default_beta_ind.append(0)  
            if(beta_std_Sigma[-1]==_default_sigma):
                default_beta_std_ind.append(1)
            else:
                default_beta_std_ind.append(0)            

        count=count+1

    # Set up parameters in the model settings (TO-DO'S: NOTICE THAT WE NEED THE ERROR VARIANCE TOO)

    ### TO-DO's

    model_settings = data.get('model_settings') or {}
    # Blank degrees of freedom falls back to the default L (init_theta also resets L < 3 to the default)
    L=_to_float(model_settings.get('error_degree_of_freedom'), _default_L)
    # Need to check if var_error is the default. If yes, then set it to zero.
    std_var_error=_to_float(model_settings.get('error_scale'), _default_sigma)
    if(std_var_error==3.16):
        var_error=0
    else:
        var_error=std_var_error**2

    ###

    reward_lower=_require_float(model_settings, 'min_proximal_outcome', 'the proximal outcome')
    reward_upper=_require_float(model_settings, 'max_proximal_outcome', 'the proximal outcome')

    alpha0_mu.append( _to_float(model_settings.get('intercept_prior_mean'), _default_mu) )
    alpha0_std_Sigma.append( _to_float(model_settings.get('intercept_prior_standard_deviation'), _default_sigma) )

    if(alpha0_mu[-1]==_default_mu):
        default_alpha_ind.append(1)
    else:
        default_alpha_ind.append(0)
    if(alpha0_std_Sigma[-1]**2==_default_sigma_2):
        default_alpha_std_ind.append(1)
    else:
        default_alpha_std_ind.append(0)

    beta_mu.append( _to_float(model_settings.get('treatment_prior_mean'), _default_mu) )
    beta_std_Sigma.append( _to_float(model_settings.get('treatment_prior_standard_deviation'), _default_sigma) )

    if(beta_mu[-1]==_default_mu):
        default_beta_ind.append(1)
    else:
        default_beta_ind.append(0) 
    if(beta_std_Sigma[-1]**2==_default_sigma_2):
        default_beta_std_ind.append(1)
    else:
        default_beta_std_ind.append(0) 

    # Then modify the dimensionality of the mu's and ind's
    alpha0_mu=np.expand_dims(alpha0_mu,axis=1)
    beta_mu=np.expand_dims(beta_mu,axis=1)
    default_alpha_ind=np.expand_dims(default_alpha_ind,axis=1)
    default_beta_ind=np.expand_dims(default_beta_ind,axis=1)
    default_alpha_std_ind=np.expand_dims(default_alpha_std_ind,axis=1)
    default_beta_std_ind=np.expand_dims(default_beta_std_ind,axis=1)
    alpha0_std_Sigma=np.array(alpha0_std_Sigma)
    beta_std_Sigma=np.array(beta_std_Sigma)

    # Set up parameters in the intervention settings
    intervention_settings = data.get('intervention_settings') or {}
    lower_clip=_require_float(intervention_settings, 'intervention_probability_lower_bound', 'the intervention probability')
    upper_clip=_require_float(intervention_settings, 'intervention_probability_upper_bound', 'the intervention probability')

    # Here is the list of parameters we need:
    # default_alpha_ind, alpha0_mu, alpha0_std_Sigma, default_beta_ind, beta_mu, beta_std_Sigma, L, var_error, action_center_ind
    # lower_clip, upper_clip
    # If the var_error is using default values, set it to be zero for function init_theta
    
    state_med = 0.5* (state_lower + state_upper)
    state_half_range = 0.5* (state_upper - state_lower)
    reward_med = 0.5* (reward_lower + reward_upper)
    reward_half_range = 0.5* (reward_upper - reward_lower)

    stand_beta_mu, stand_beta_Sigma, L, stand_error = init_theta(default_alpha_ind, alpha0_mu, alpha0_std_Sigma, default_beta_ind, beta_mu, beta_std_Sigma, L, var_error, \
               state_med, state_half_range, reward_med, reward_half_range, action_center_ind, default_alpha_std_ind, default_beta_std_ind)


    # kwargs will the key-value paramters, you can itereate over it and get the values
    # Goal: create stand_action_state
    ## This part: Discuss with Ali
    ## For now, let's assume the order is the same 

    stand_action_state=[]
    idx_beta=(action_center_ind==1)
    beta_state_med=state_med[idx_beta.flatten(),:]
    beta_state_half_range=state_half_range[idx_beta.flatten(),:]

#     count=0
#     for k,v in kwargs.items():
#         #here you have variable name as k and value of the variable as v

#         curr_stand_action_state= (v-beta_state_med[count])/(beta_state_half_range[count])
#         stand_action_state.append(curr_stand_action_state)
#         # if k=="Some_var_name":
#         #     print("If code", k,v)
    
    for k in range(len(beta_state_med)):
        v=float(action_state_dict[action_state_name[k]])
        curr_stand_action_state= (v-beta_state_med[k])/(beta_state_half_range[k])
        stand_action_state.append(curr_stand_action_state)
    
    pi = decision(stand_action_state, stand_beta_mu, stand_beta_Sigma, L, stand_error, lower_clip, upper_clip)

    return pi*100

# The following is my helper function


def init_theta(default_alpha_ind, alpha0_mu, alpha0_std_Sigma, default_beta_ind, beta_mu, beta_std_Sigma, L, var_error, \
               state_med, state_half_range, reward_med, reward_half_range, action_center_ind, default_alpha_std_ind, default_beta_std_ind):
    # First setup L and the error
    if(L < 3):
        L = _default_L
    if(var_error == 0):
        var_error = _default_sigma0_2 * reward_half_range**2
        stand_error = _default_sigma0_2
    else:
        stand_error = var_error / (reward_half_range**2)
          
    default_beta_ind_no_intercept = np.copy(default_beta_ind)
    default_beta_std_ind_no_intercept = np.copy(default_beta_std_ind)
        
    # First, transform the standard deviation of alpha0 and beta to a scale of the error variance (Eq. A.7)
    beta_sigma_2 = (beta_std_Sigma**2)/var_error*(L-2)/L
            
    # Setup the unstandardized beta priors with the default (without the intercept)
    default_beta_ind_no_intercept[-1] = 0
    idx_beta=(action_center_ind==1)
    beta_state_half_range=state_half_range[idx_beta.flatten(),:]
    idx=(default_beta_ind_no_intercept==1)

    default_beta_std_ind_no_intercept[-1] = 0
    std_idx=(default_beta_std_ind_no_intercept==1)
        
    if(idx.sum()>0):
        idx_no_intercept=idx[:-1,:]
        beta_mu[idx.flatten(),:] = _default_mu*\
            reward_half_range*np.ones((idx.sum(),1))/beta_state_half_range[idx_no_intercept.flatten(),:]
    if(std_idx.sum()>0):
        std_idx_no_intercept=std_idx[:-1,:]
        beta_sigma_2[std_idx.flatten()] = _default_sigma_2*\
            np.ones((std_idx.sum()))/(beta_state_half_range[std_idx_no_intercept.flatten(),0]**2)
                
    # Setup the unstandardized beta priors for the intercept
    if(default_beta_ind[-1]==1):
        idx_beta=(action_center_ind==1)
        beta_state_med=state_med[idx_beta.flatten(),:]
        beta_mu[-1,:] = _default_mu*reward_half_range-sum(beta_mu[:-1,:]*beta_state_med)
        
    if(default_beta_std_ind[-1]==1):
        idx_beta=(action_center_ind==1)
        beta_state_med=state_med[idx_beta.flatten(),:]
        
        tmp_sigma_2 = beta_sigma_2[:-1]*(beta_state_med[:,0]**2)
        tmp = _default_sigma_2-tmp_sigma_2.sum()
        if(tmp<0):
            beta_sigma_2[-1]=_default_beta_sigma0_2
        else:
            beta_sigma_2[-1]=tmp
    
            

        
    # Setup the transformation matrix for alpha0
    idx_beta=(action_center_ind==1)
    beta_state_half_range=state_half_range[idx_beta.flatten(),:]
    tmp = np.append(beta_state_half_range[:,0],1)
    B_beta = np.diag(tmp)
    beta_state_med=state_med[idx_beta.flatten(),:]
    B_beta[-1,:-1] = beta_state_med[:,0]
    Sigma_beta = np.diag(beta_sigma_2)
        
    # Transform the mean and the variance
    stand_beta_mu=1/reward_half_range*np.matmul(B_beta,beta_mu)
    stand_beta_Sigma=np.matmul(np.matmul(B_beta,Sigma_beta),np.transpose(B_beta))
        
    return stand_beta_mu, stand_beta_Sigma, L, stand_error

def decision(stand_action_state, stand_beta_mu, stand_beta_Sigma, L, stand_error, lower_clip, upper_clip):

        
    # mu_t and Sigma_t are associated with the f(S)*beta
    if len(stand_action_state) == 0:  # Added by YS
        stand_action_state = np.array(stand_action_state)  # Added by YS
        stand_action_state = stand_action_state[:, np.newaxis]  # Added by YS
    stand_action_state=np.concatenate((stand_action_state, np.ones((1,1))),axis=0)
    mu_t=np.matmul(np.transpose(stand_action_state),stand_beta_mu)
    Sigma_t=np.matmul(np.transpose(stand_action_state),stand_beta_Sigma)
        
    # Notice that the posterior variance of f(S)*beta is scaled by error
    Sigma_t= stand_error*np.matmul(Sigma_t,stand_action_state)
    scale_t=np.sqrt(Sigma_t[0,0])
    pi=1-t.cdf(0, L, loc=mu_t[0,0], scale=scale_t)
    pi=max(lower_clip,pi)
    pi=min(upper_clip,pi)

    return round(pi,2) 
