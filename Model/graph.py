import numpy as np
import matplotlib.pyplot as plt
from scipy.interpolate import interp1d
from scipy.optimize import minimize
import mysql.connector
from datetime import datetime, timedelta
import os
import json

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

def ideal_curve_func(wound_type, S0):
    params = wound_params.get(wound_type.lower(), wound_params['abrasions'])
    T_est = compute_T_est(S0, params)
    formula = params['formula']
    param = params['parameter']
    
    # All functions are designed so that at t ~ T_est the ideal curve is nearly 0.
    if formula == 'power':
        # S(t) = S0 * (1 - (t/T_est)^p)
        func = lambda t: np.maximum(S0 * (1 - (t / T_est)**param), 0)
        # First derivative of power function
        dfunc = lambda t: np.where(t < T_est, -S0 * param * (t / T_est)**(param-1) / T_est, 0)
    elif formula == 'exponential':
        # S(t) = S0 * exp(-k*t) where we set k such that S(T_est)=0.01*S0.
        k = -np.log(0.01) / T_est
        func = lambda t: S0 * np.exp(-k * t)
        # First derivative of exponential function
        dfunc = lambda t: -k * S0 * np.exp(-k * t)
    elif formula == 'gompertz':
        # Adjusted Gompertz function with earlier cutoff
        c = 5.0 / T_est  # Higher value for faster initial decay
        
        # For Gompertz, use a higher threshold (1.5 absolute or ~7.5% of initial value)
        # when determining the target value for parameter calculation
        threshold_value = max(1.5, 0.075 * S0)
        target_ratio = threshold_value / S0
        target = -np.log(target_ratio)
        
        # Calculate appropriate b parameter
        b = target / (1 - np.exp(-c * T_est * 0.7))  # Use 70% of T_est for faster convergence
        
        # Create a modified function that cuts off at threshold
        raw_func = lambda t: S0 * np.exp(-b * (1 - np.exp(-c * t)))
        
        # Modified function with cutoff at threshold_value
        func = lambda t: np.maximum(0, raw_func(t) - threshold_value) + threshold_value
        
        # First derivative (approximated for the modified function)
        raw_dfunc = lambda t: S0 * b * c * np.exp(-c * t) * np.exp(-b * (1 - np.exp(-c * t)))
        dfunc = lambda t: np.where(raw_func(t) > threshold_value, raw_dfunc(t), 0)
        
    elif formula == 'logistic':
        # S(t) = S0 / (1 + exp(a*(t - T_est/2)))
        a = param / T_est
        func = lambda t: S0 / (1 + np.exp(a * (t - T_est/2)))
        # First derivative of logistic function
        dfunc = lambda t: -S0 * a * np.exp(a * (t - T_est/2)) / (1 + np.exp(a * (t - T_est/2)))**2
    else:
        func = lambda t: np.maximum(S0 * (1 - t / T_est), 0)
        dfunc = lambda t: np.where(t < T_est, -S0 / T_est, 0)
    
    return func, dfunc, T_est

def compute_intercept(func, S_initial, start=0, wound_type=None):
    """Find when the curve reaches the healing threshold"""
    
    # For Gompertz functions, use a higher threshold (1.5 absolute)
    if wound_type and wound_params.get(wound_type.lower(), {}).get('formula') == 'gompertz':
        threshold = 1.5  # Absolute value of 1.5
    else:
        threshold = 0.01 * S_initial  # 1% of initial for other curves
    
    # Use binary search for efficiency
    t_min = start
    t_max = start + 5 * S_initial + 50  # Reduced range
    
    # Check if already below threshold
    if func(t_min) <= threshold:
        return t_min
    
    # Check if never reaches threshold in our time horizon
    if func(t_max) > threshold:
        return t_max  # Return max time if no intercept found
    
    # Binary search
    while t_max - t_min > 0.1:  # 0.1 day precision
        t_mid = (t_min + t_max) / 2
        if func(t_mid) <= threshold:
            t_max = t_mid
        else:
            t_min = t_mid
    
    return t_max

def find_matching_slope_point(t_data, s_data, wound_type):
    """
    Find a point on the ideal curve where the slope matches the measured data trend
    and value can be scaled to match the last measurement point
    """
    # Get the last measurement point
    t_last = t_data[-1]
    s_last = s_data[-1]
    
    # Calculate the slope at the last measured point
    if len(t_data) > 1:
        # Use linear interpolation to get a trend line
        interp_func = interp1d(t_data, s_data, kind='linear', fill_value="extrapolate")
        
        # Calculate slope using numerical differentiation
        h = 0.01  # Small value for better precision
        measured_slope = (interp_func(t_last + h) - interp_func(t_last)) / h
    else:
        # Default slope if only one point (can't calculate)
        measured_slope = -0.1  # Small negative value as a default
    
    # Get an ideal curve based on the initial severity (original start)
    S0_overall = s_data[0]  
    ideal_func, ideal_dfunc, T_est = ideal_curve_func(wound_type, S0_overall)
    
    # Find where this ideal curve has the same slope
    def slope_diff_squared(t):
        # Must be within valid range
        if t <= 0 or t >= T_est:
            return 1000  # Large penalty for out of range
        
        ideal_slope = ideal_dfunc(t)
        # Calculate slope ratio for scaling
        ratio = measured_slope / ideal_slope if ideal_slope != 0 else 1000
        
        # We want slopes to match direction and have similar magnitude
        return (ratio - 1)**2
    
    # Find the point on the ideal curve with matching slope
    try:
        # Try range of possible points 
        result = minimize(slope_diff_squared, T_est/2, bounds=[(0.01, 0.99*T_est)])
        t_match = result.x[0]
        
        # Calculate the scaling factor to match value at last point
        scale_factor = s_last / ideal_func(t_match)
        
        return t_match, scale_factor
    except:
        # Fallback: use a point 1/3 along the ideal curve
        t_match = T_est / 3
        scale_factor = s_last / ideal_func(t_match)
        return t_match, scale_factor

def get_wound_data_from_db(wound_id):
    """Query the database for wound analysis data for a specific wound ID"""
    print(f"Querying database for wound ID {wound_id}...")
    start_time = datetime.now()
    
    try:
        # Connect to the database with timeout
        conn = mysql.connector.connect(
            host='localhost',
            user='root',
            password='password',
            database='aidamigo',
            connection_timeout=5  # 5 second connection timeout
        )
        
        cursor = conn.cursor(dictionary=True)
        
        # Query wound_analysis table for the specified wound_id
        cursor.execute("""
            SELECT wound_id, pwat, timestamp
            FROM wound_analysis
            WHERE wound_id = %s
            ORDER BY timestamp ASC
            LIMIT 10  # Limit the number of records for performance
        """, (wound_id,))
        
        results = cursor.fetchall()
        
        if not results:
            print(f"No data found for wound_id {wound_id}")
            return None
        
        # Convert query results to the format needed for plot_healing
        # Calculate days since first measurement
        first_timestamp = results[0]['timestamp']
        
        data = []
        for row in results:
            # Calculate days since first measurement
            days = (row['timestamp'] - first_timestamp).total_seconds() / (24 * 3600)
            # Round to nearest day
            days_rounded = round(days)
            # Create tuple of (day, pwat)
            data.append((days_rounded, row['pwat']))
        
        time_taken = (datetime.now() - start_time).total_seconds()
        print(f"Retrieved {len(data)} data points in {time_taken:.2f} seconds")
        return data
        
    except mysql.connector.Error as err:
        print(f"Database error: {err}")
        return None
    except Exception as e:
        print(f"Unexpected error: {e}")
        return None
    finally:
        if 'conn' in locals() and conn.is_connected():
            cursor.close()
            conn.close()
            print("Database connection closed")

def get_wound_type_from_db(wound_id):
    """Query the database to get the wound type for a specific wound ID"""
    try:
        # Connect to the database
        conn = mysql.connector.connect(
            host='localhost',
            user='root',
            password='password',  # Match your database password
            database='aidamigo'
        )
        
        cursor = conn.cursor(dictionary=True)
        
        # Query wound_analysis table to get the wound_type directly
        cursor.execute("""
            SELECT wound_type
            FROM wound_analysis
            WHERE wound_id = %s
            LIMIT 1
        """, (wound_id,))
        
        result = cursor.fetchone()
        
        if result and result['wound_type']:
            wound_type = result['wound_type'].lower()
            print(f"Retrieved wound type '{wound_type}' from wound_analysis table for wound ID {wound_id}")
            return wound_type
        
        # Default wound type if not found
        print(f"No wound type found for wound_id {wound_id}, using default")
        return "burns"
        
    except mysql.connector.Error as err:
        print(f"Database error when getting wound type: {err}")
        return "burns"  # Default on error
    except Exception as e:
        print(f"Unexpected error when getting wound type: {e}")
        return "burns"  # Default on error
    finally:
        if 'conn' in locals() and conn.is_connected():
            cursor.close()
            conn.close()

def plot_healing_to_file(wound_type, data, output_path):
    """Modified version of plot_healing that saves to a file instead of displaying"""
    print(f"Generating plot for wound type '{wound_type}'...")
    start_time = datetime.now()
    
    # Set a lower DPI for faster rendering
    plt.rcParams['figure.dpi'] = 80
    
    # Use a simpler plotting style for performance
    plt.style.use('fast')
    
    # Reduce the number of points in curves for faster rendering
    num_points = 100  # Reduced from 200

    # Overall ideal curve from initial measurement
    S0_overall = data[0][1]
    ideal_func_overall, _, T_est_overall = ideal_curve_func(wound_type, S0_overall)
    
    # Compute overall ideal total healing time
    overall_healing_time = compute_intercept(ideal_func_overall, S0_overall, start=0, wound_type=wound_type)
    
    # Measured data
    measured_t = np.array([pt[0] for pt in data])
    measured_scores = np.array([pt[1] for pt in data])
    
    # Create interpolation for measured data
    if len(measured_t) > 1:
        interp_func = interp1d(measured_t, measured_scores, kind='linear', fill_value="extrapolate")
        t_meas_curve = np.linspace(measured_t[0], measured_t[-1], num_points)
        meas_curve = interp_func(t_meas_curve)
    else:
        t_meas_curve = measured_t
        meas_curve = measured_scores

    # Last measurement point
    current_time = measured_t[-1]
    S_last = measured_scores[-1]
    
    # Find a point on the ideal curve where slope matches the measured data trend
    t_match, scale_factor = find_matching_slope_point(measured_t, measured_scores, wound_type)
    
    # Create a scaled and shifted ideal function
    scaled_ideal_func = lambda t: scale_factor * ideal_func_overall(t)
    
    # Find when the scaled function reaches the healing threshold
    healing_time = compute_intercept(scaled_ideal_func, S0_overall, start=t_match, wound_type=wound_type)
    
    # Time shift to align with the last measurement
    time_shift = current_time - t_match
    total_healing_time = healing_time + time_shift
    
    # Calculate remaining healing time
    remaining_time = total_healing_time - current_time
    
    # Calculate ideal remaining time
    ideal_remaining_time = overall_healing_time - current_time
    
    # Calculate healing pace difference
    pace_difference = remaining_time - ideal_remaining_time

    # Plot with fewer points for better performance
    t_ideal = np.linspace(0, overall_healing_time * 1.1, num_points)
    s_ideal = ideal_func_overall(t_ideal)
    
    t_predicted = np.linspace(t_match, healing_time, num_points)
    s_predicted = scaled_ideal_func(t_predicted)
    
    t_predicted_shifted = t_predicted - t_match + current_time

    print(f"Calculations completed in {(datetime.now() - start_time).total_seconds():.2f}s. Drawing plot...")
    
    plt.figure(figsize=(8, 5))  # Smaller figure size for faster rendering
    plt.plot(t_ideal, s_ideal, 'b--', label='Reference Ideal Curve')
    plt.plot(t_meas_curve, meas_curve, 'g-', label='Measured Data Trend')
    plt.scatter(measured_t, measured_scores, color='red', zorder=5, label='Data Points')
    plt.plot(t_predicted_shifted, s_predicted, 'm-', label='Predicted Healing Curve')
    
    # Mark healing point
    plt.axvline(x=total_healing_time, color='gray', linestyle=':')
    
    # For gompertz, show the threshold is different
    if wound_params.get(wound_type.lower(), {}).get('formula') == 'gompertz':
        threshold = 1.5
        plt.axhline(y=threshold, color='gray', linestyle=':')
        plt.scatter([total_healing_time], [threshold], color='red', marker='x', s=100, zorder=5)
        healing_label = f"PWAT = {threshold:.1f}"
    else:
        threshold = 0.01 * S0_overall
        plt.scatter([total_healing_time], [threshold], color='red', marker='x', s=100, zorder=5)
        healing_label = f"PWAT = {threshold:.1f} (1% of initial)"
    
    plt.xlabel('Time (days)')
    plt.ylabel('PWAT Score')
    plt.title(f'Healing Curve: {wound_type.capitalize()}')
    plt.legend(loc='best', fontsize='small')
    plt.grid(True, alpha=0.3)  # Lighter grid for faster rendering
    plt.ylim(bottom=0)
    
    # Save the plot with lower quality for speed
    print(f"Saving plot to {output_path}...")
    plt.savefig(output_path, dpi=80, bbox_inches='tight')
    plt.close()
    
    time_taken = (datetime.now() - start_time).total_seconds()
    print(f"Plot created and saved in {time_taken:.2f} seconds")
    
    # Return healing info as JSON - fix numpy type serialization
    healing_info = {
        "initialPwat": int(S0_overall) if hasattr(S0_overall, 'dtype') else S0_overall,
        "currentDay": int(current_time) if hasattr(current_time, 'dtype') else current_time,
        "idealHealingTime": round(float(overall_healing_time), 1),
        "predictedHealingTime": round(float(total_healing_time), 1),
        "remainingTime": round(float(remaining_time), 1),
        "paceDifference": round(float(pace_difference), 1)
    }
    
    print(json.dumps(healing_info))
    return healing_info

# Main execution block - simplified for better Node.js integration
if __name__ == "__main__":
    import sys
    import traceback
    
    try:
        print(f"Healing.py started at {datetime.now().isoformat()}")
        
        # Check if wound_id is provided as argument
        if len(sys.argv) >= 2:
            wound_id = sys.argv[1]
            output_path = sys.argv[2] if len(sys.argv) >= 3 else None
            
            print(f"Processing wound ID: {wound_id}")
            
            # Get wound type directly from database
            wound_type = get_wound_type_from_db(wound_id)
            print(f"Using wound type: {wound_type}")
                
            # Get wound data from database
            data = get_wound_data_from_db(wound_id)
            
            # If no data found, use sample data
            if not data or len(data) < 2:  # Need at least 2 points
                print("Insufficient data from database. Using sample data.")
                data = [
                    (0, 20),     # Initial measurement (day 0)
                    (3, 18),     # First follow-up
                    (6, 15),     # Second follow-up
                    (9, 12)      # Current measurement
                ]
            
            # If output path is provided, save graph to file
            if output_path:
                print(f"Generating graph and saving to: {output_path}")
                healing_info = plot_healing_to_file(wound_type, data, output_path)
                print(f"Graph saved successfully to: {output_path}")
                sys.exit(0)  # Explicit successful exit
            else:
                print("No output path provided, skipping visualization")
                print(json.dumps({
                    "error": "No output path provided",
                    "message": "Cannot generate graph without an output path"
                }))
                sys.exit(1)  # Exit with error
                
        else:
            print("No wound ID provided. Please specify a wound ID.")
            sys.exit(1)  # Exit with error
            
    except Exception as e:
        print(f"Error during execution: {e}")
        print("Full traceback:")
        traceback.print_exc()
        sys.exit(1)  # Exit with error
