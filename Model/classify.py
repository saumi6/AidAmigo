from fastai.vision.all import *
import os
import pathlib
import warnings
import sys

# Suppress all warnings
warnings.filterwarnings("ignore")

def predict_wound_simple(model_path, img_path):
    """
    Returns only the predicted class name for a wound image
    
    Args:
        model_path: Path to the saved model (.pkl file)
        img_path: Path to the wound image to classify
    
    Returns:
        Just the class name as a string
    """
    try:
        # Check if file exists first
        if not os.path.exists(img_path):
            return "Error: Image file not found"
            
        if not os.path.exists(model_path):
            return "Error: Model file not found"
        
        # Windows path compatibility fix
        import pathlib
        temp = pathlib.PosixPath
        pathlib.PosixPath = pathlib.WindowsPath
        
        # Load model and make prediction
        learn = load_learner(model_path)
        pathlib.PosixPath = temp
        
        # Predict and return only the class name
        img = PILImage.create(img_path)
        pred_class, _, _ = learn.predict(img)
        
        # Return just the class name as string
        return str(pred_class)
        
    except Exception as e:
        return f"Error: {str(e)}"

if __name__ == "__main__":
    if len(sys.argv) == 2:
        img_path = sys.argv[1]
    else:
        img_path = r"./abrasions (1).jpg"  # Default image path for testing
    
    model_path = r"./model.pkl"
    
    # Print just the class name
    print(predict_wound_simple(model_path, img_path))