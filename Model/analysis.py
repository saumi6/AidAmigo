import numpy as np
import matplotlib.pyplot as plt
from scipy.optimize import minimize
import subprocess
import sys
import os

wound_params = {
    'abrasions':       {'T_min': 3,   'T_max': 7,   'formula': 'power',       'parameter': 1.5},
    'bruises':         {'T_min': 10,  'T_max': 21,  'formula': 'exponential', 'parameter': 0.05},
    'burns':           {'T_min': 3,   'T_max': 14,  'formula': 'gompertz',    'parameter': 3.0},
    'cuts':            {'T_min': 3,   'T_max': 14,  'formula': 'power',       'parameter': 1.5},
    'diabetic wounds': {'T_min': 78,  'T_max': 133, 'formula': 'logistic',    'parameter': 10.0},
    'lacerations':     {'T_min': 5,   'T_max': 10,  'formula': 'power',       'parameter': 2.0},
    'pressure wounds': {'T_min': 19,  'T_max': 31,  'formula': 'gompertz',    'parameter': 2.5},
    'surgical wounds': {'T_min': 14,  'T_max': 21,  'formula': 'logistic',    'parameter': 10.0},
    'venous wounds':   {'T_min': 60,  'T_max': 120, 'formula': 'gompertz',    'parameter': 3.5}
}

def compute_T_est(S0, params):
    T_min = params['T_min']
    T_max = params['T_max']
    return T_min + (S0 / 32) * (T_max - T_min)

def create_formula_function(formula, param, T_est, S0):
    """Create a function based on the formula type"""
    if formula == 'power':
        return lambda t: np.maximum(S0 * (1 - (t / T_est)**param), 0)
    elif formula == 'exponential':
        k = -np.log(0.01) / T_est
        return lambda t: S0 * np.exp(-k * t)
    elif formula == 'gompertz':
        c = 3.0 / T_est
        return lambda t: S0 * np.exp(-param * (1 - np.exp(-c * t)))
    elif formula == 'logistic':
        a = param / T_est
        return lambda t: S0 / (1 + np.exp(a * (t - T_est/2)))
    else:
        return lambda t: np.maximum(S0 * (1 - t / T_est), 0)

def poly_fit_curve(t_data, s_data, degree=3):
    """Fit a polynomial curve to the data"""
    coefs = np.polyfit(t_data, s_data, degree)
    poly = np.poly1d(coefs)
    return poly

def create_wound_specific_prediction(t_data, s_data, wound_type, S0):
    """
    Create a curve that:
    1. Uses polynomial fit for measured data points
    2. Uses the appropriate wound formula after the last measurement,
       adjusted to match value and slope at the transition point
    """
    # Get the wound parameters
    params = wound_params.get(wound_type.lower(), wound_params['abrasions'])
    formula = params['formula']
    param = params['parameter']
    
    # Compute an adjusted T_est based on current progress
    T_est_original = compute_T_est(S0, params)
    
    # Fit polynomial to the measured data
    poly = poly_fit_curve(t_data, s_data)
    
    # Get value and derivative at the last measurement point
    t_last = t_data[-1]
    s_last = s_data[-1]
    
    poly_deriv = poly.deriv()(t_last)
    
    # Create the original formula function (unscaled)
    original_func = create_formula_function(formula, param, T_est_original, S0)
    
    # Calculate scaling and time shift to match at transition point
    # We want to find parameters such that:
    # 1. f(t_last) = s_last
    # 2. f'(t_last) ≈ poly_deriv
    
    def objective_function(params):
        # Unpack parameters
        scale, t_shift, T_est_adj = params
        
        # Create adjusted formula function
        adjusted_func = create_formula_function(formula, param, T_est_adj, S0)
        
        # Function value at t_last
        func_val = scale * adjusted_func(t_last - t_shift)
        
        # Approximate derivative at t_last using finite differences
        h = 0.001
        func_deriv = scale * (adjusted_func(t_last + h - t_shift) - adjusted_func(t_last - t_shift)) / h
        
        # Error terms: weighted sum of squared errors for value and derivative
        value_error = (func_val - s_last)**2
        deriv_error = (func_deriv - poly_deriv)**2
        
        # Total error (weighted)
        total_error = value_error + 0.1 * deriv_error
        
        return total_error
    
    # Initial guess: scale=1, t_shift=0, T_est=original T_est
    initial_guess = [1.0, 0.0, T_est_original]
    
    # Bounds for parameters
    bounds = [(0.1, 10.0), (0, t_last), (T_est_original*0.5, T_est_original*2.0)]
    
    # Optimize parameters
    try:
        result = minimize(objective_function, initial_guess, bounds=bounds, method='L-BFGS-B')
        scale, t_shift, T_est_adj = result.x
        
        # Create the final adjusted function
        adjusted_func = create_formula_function(formula, param, T_est_adj, S0)
        final_func = lambda t: scale * adjusted_func(t - t_shift) if t >= t_last else poly(t)
        
        # Generate points for the polynomial part
        t_poly = np.linspace(t_data[0], t_last, 100)
        s_poly = poly(t_poly)
        
        # Generate points for the formula part
        max_heal_time = t_last + 2 * T_est_adj
        t_formula = np.linspace(t_last, max_heal_time, 500)
        s_formula = np.array([final_func(t) for t in t_formula])
        
        # Find when the curve reaches healing threshold (1% of initial)
        healing_threshold = 0.01 * S0
        
        # Find healing time using binary search
        t_min = t_last
        t_max = max_heal_time
        
        # Check if already healed
        if final_func(t_min) <= healing_threshold:
            healing_time = t_min
        else:
            # Check if never heals within our time horizon
            if final_func(t_max) > healing_threshold:
                healing_time = t_max  # Set to max time if not reaching threshold
            else:
                # Binary search for the healing time
                while t_max - t_min > 0.1:
                    t_mid = (t_min + t_max) / 2
                    if final_func(t_mid) <= healing_threshold:
                        t_max = t_mid
                    else:
                        t_min = t_mid
                
                healing_time = t_max
        
        remaining_time = healing_time - t_last
        
        return final_func, t_poly, s_poly, t_formula, s_formula, healing_time, remaining_time, T_est_adj
        
    except Exception as e:
        print(f"Error in optimization: {e}")
        print("Using fallback approach...")
        
        # Fallback to a simpler approach
        t_poly = np.linspace(t_data[0], t_last, 100)
        s_poly = poly(t_poly)
        
        # Simple scaling of the original function
        scale_factor = s_last / original_func(0)
        final_func = lambda t: scale_factor * original_func(t - t_last) if t >= t_last else poly(t)
        
        max_heal_time = t_last + 2 * T_est_original
        t_formula = np.linspace(t_last, max_heal_time, 500)
        s_formula = np.array([final_func(t) for t in t_formula])
        
        # Find healing time
        healing_threshold = 0.01 * S0
        healed_times = t_formula[s_formula <= healing_threshold]
        healing_time = healed_times[0] if healed_times.size > 0 else max_heal_time
        
        remaining_time = healing_time - t_last
        
        return final_func, t_poly, s_poly, t_formula, s_formula, healing_time, remaining_time, T_est_original

def compute_reference_healing_time(wound_type, S0):
    """Compute healing time using the reference ideal curve"""
    params = wound_params.get(wound_type.lower(), wound_params['abrasions'])
    T_est = compute_T_est(S0, params)
    formula = params['formula']
    param = params['parameter']
    
    ideal_func = create_formula_function(formula, param, T_est, S0)
    
    # Binary search for healing time
    threshold = 0.01 * S0
    t_min = 0
    t_max = 5 * T_est
    
    if ideal_func(t_min) <= threshold:
        return t_min
    
    if ideal_func(t_max) > threshold:
        return t_max
    
    while t_max - t_min > 0.1:
        t_mid = (t_min + t_max) / 2
        if ideal_func(t_mid) <= threshold:
            t_max = t_mid
        else:
            t_min = t_mid
    
    return t_max

def plot_healing(wound_type, data):
    S0 = data[0][1]
    
    # Get reference ideal healing time
    reference_healing_time = compute_reference_healing_time(wound_type, S0)
    
    # Get the measured data
    t_data = np.array([pt[0] for pt in data])
    s_data = np.array([pt[1] for pt in data])
    
    # Create the wound-specific prediction curve
    result = create_wound_specific_prediction(t_data, s_data, wound_type, S0)
    
    final_func, t_poly, s_poly, t_formula, s_formula, healing_time, remaining_time, T_est_adj = result
    
    # Create the reference ideal curve
    params = wound_params.get(wound_type.lower(), wound_params['abrasions'])
    T_est_reference = compute_T_est(S0, params)
    ref_func = create_formula_function(params['formula'], params['parameter'], T_est_reference, S0)
    
    t_ref = np.linspace(0, max(reference_healing_time, healing_time) * 1.1, 500)
    s_ref = np.array([ref_func(t) for t in t_ref])

    plt.figure(figsize=(10, 6))
    plt.plot(t_ref, s_ref, 'b--', label='Reference Ideal Curve')
    plt.plot(t_poly, s_poly, 'g-', linewidth=2, label='Fitted to Measurements')
    plt.plot(t_formula, s_formula, 'r-', linewidth=2, label=f'Predicted Healing ({params["formula"].capitalize()})')
    plt.scatter(t_data, s_data, color='black', s=50, zorder=5, label='Measured Points')
    
    plt.xlabel('Time (days)')
    plt.ylabel('PWAT Score')
    plt.title(f'Healing Curve for {wound_type.capitalize()} (Initial PWAT = {S0})')
    plt.legend()
    plt.grid(True)
    plt.ylim(bottom=0)
    
    # Mark the healing point
    plt.axvline(x=healing_time, color='gray', linestyle=':')
    plt.scatter([healing_time], [0.01*S0], color='red', marker='x', s=100, zorder=5)
    plt.text(healing_time, 0.05*S0, f'Predicted healing: Day {healing_time:.1f}', 
             horizontalalignment='center')
    
    plt.show()

    # Display the results
    current_time = t_data[-1]
    ideal_remaining_time = reference_healing_time - current_time
    
    print(f"Initial severity (PWAT): {S0}")
    print(f"Current time: Day {current_time}")
    print(f"Reference ideal healing time (from day 0): {reference_healing_time:.1f} days")
    print(f"Ideal remaining time: {ideal_remaining_time:.1f} days")
    print(f"Predicted healing time (from measurements): {healing_time:.1f} days")
    print(f"Predicted remaining time: {remaining_time:.1f} days")
    
    diff = remaining_time - ideal_remaining_time
    if diff > 0:
        print(f"The wound is healing {diff:.1f} days slower than the ideal pace")
    elif diff < 0:
        print(f"The wound is healing {-diff:.1f} days faster than the ideal pace")
    else:
        print("The wound is healing at the ideal pace")
    
    print(f"Formula used for prediction: {params['formula']}")
    print(f"Original T_est: {T_est_reference:.1f} days")
    print(f"Adjusted T_est: {T_est_adj:.1f} days")

if __name__ == "__main__":
    # Check if an image path was provided as an argument
    if len(sys.argv) < 2:
        print("Usage: python healing.py <image_path> [measurement_data]")
        print("Example: python healing.py wound.jpg \"0,20 3,18 6,15\"")
        sys.exit(1)
    
    # Get the image path from command line arguments
    image_path = sys.argv[1]
    
    # Make sure the image path exists
    if not os.path.exists(image_path):
        print(f"Error: Image file not found at path: {image_path}")
        print("Using default wound type (abrasions)")
        wound_type = 'abrasions'
    else:
        # Call classify.py to get the wound type
        try:
            # Use absolute paths to be safe
            script_dir = os.path.dirname(os.path.abspath(__file__))
            classify_script = os.path.join(script_dir, 'classify.py')
            img_path_abs = os.path.abspath(image_path)
            
            # Run classify.py with the image path and capture the output
            result = subprocess.run([sys.executable, classify_script, img_path_abs], 
                                  capture_output=True, text=True)
            
            # Get just the last word from stdout (which should be the wound type)
            stdout_text = result.stdout.strip()
            words = stdout_text.split()
            
            # If there are any words, take the last one and convert to lowercase
            if words:
                wound_type = words[-1].lower()
                
                # Check if the wound type is valid
                if wound_type not in wound_params:
                    print(f"Warning: Unknown wound type '{wound_type}'")
                    print("Using default wound type (abrasions)")
                    wound_type = 'abrasions'
                else:
                    print(f"Detected wound type: {wound_type}")
            else:
                print("No output from classify.py")
                print("Using default wound type (abrasions)")
                wound_type = 'abrasions'
            
        except Exception as e:
            print(f"Error running classify.py: {e}")
            print("Using default wound type (abrasions)")
            wound_type = 'abrasions'
    
    # Get measurement data from command line or use default
    if len(sys.argv) > 2:
        try:
            # Parse measurement data from format like "0,20 3,18 6,15"
            data_str = sys.argv[2]
            data_points = data_str.split()
            data = []
            
            for point in data_points:
                day, score = point.split(',')
                data.append((float(day), float(score)))
                
        except Exception as e:
            print(f"Error parsing measurement data: {e}")
            print("Using default measurement data")
            data = [(0, 20), (3, 18), (6, 15)]
    else:
        # Use default measurement data if none provided
        data = [(0, 20), (3, 18), (6, 15)]
    
    # Call the main plotting function with the wound type and data
    plot_healing(wound_type, data)